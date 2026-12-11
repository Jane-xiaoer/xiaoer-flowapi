"""flowapi: call Google Flow's own generation RPCs with the session held by ego lite.

Request bodies and reply parsers come from the installed gflow-cli where it has them, so
the wire format matches what Flow's page sends; the first+last frame (nprQif), reference
(MZZa6b) and extend (fZytfe) bodies were captured from Flow's own page on 2026-12-11 with
the send blocked. The only browser work is inside one background ego tab on a Flow project
page: read the page's session tokens, mint the per-request reCAPTCHA Enterprise token Flow
demands, and POST the body with the page's own fetch(). No clicks, no typing, and the
session never leaves ego (no cookie export).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

from gflow_cli.api.dto import CreditsInfo
from gflow_cli.api.generation_route import IMAGE_WIRE_MODELS
from gflow_cli.api.image import Aspect, GenerateImageRequest, Model
from gflow_cli.api.transports._mc_common import _first_uuid
from gflow_cli.api.transports._mc_submit_observe import ogiz0b_reply_images
from gflow_cli.api.transports.batchexecute import (
    _at,
    current_workflow,
    find_record,
    generation_record,
    parse_frames,
    rpc_errors,
)
from gflow_cli.api.transports.direct_http._parse import (
    existing_record,
    failed_record,
    original_video_url,
)
from gflow_cli.api.transports.direct_http._upscale import (
    UpscaleSource,
    _derived_id,
    _expected_id,
)
from gflow_cli.api.transports.direct_http._upscale import _payload as upscale_payload
from gflow_cli.api.transports.frame_builder import (
    build_i2v_body,
    build_maseq_body,
    build_ogiz0b_body,
    build_rpc_body,
    build_t2v_body,
    centred_crop,
)
from gflow_cli.api.transports.migrated_upscale import decode_upscaled_image, sprcad_image_b64

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("FLOWAPI_CONFIG",
                             Path.home() / ".config" / "flowapi" / "config.json"))
NODE_TEMPLATE = HERE / "ego_rpc.mjs"
STATE = Path.home() / ".cache" / "flowapi"
LEDGER = STATE / "ledger.jsonl"
OUT_DIR = Path.home() / "Pictures" / "flowapi"
DEFAULT_TAB = "Flow API bridge"
AT, RC = "ATTOKENPLACEHOLDER", "RCTOKENPLACEHOLDER"
DEFAULT_MAX_CREDITS = 30
CATALOG_TTL_S = 6 * 3600
FPS = 24
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

IMAGE_MODELS = {"nano3": Model.BELUGA_THINKING_MED, "nano-pro": Model.GEM_PIX_2,
                "nano2": Model.NARWHAL, "nano2-lite": Model.HARBOR_SEAL}
ASPECTS = {"9:16": Aspect.PORTRAIT, "16:9": Aspect.LANDSCAPE, "1:1": Aspect.SQUARE,
           "4:3": Aspect.LANDSCAPE_FOUR_THREE, "3:4": Aspect.PORTRAIT_THREE_FOUR}
VIDEO_SLOT = {"9:16": 1, "16:9": 2}
MIME = {b"\xff\xd8\xff": "image/jpeg", b"\x89PN": "image/png", b"RIF": "image/webp"}
VIDEO_UPSCALE_KEYS = {"720p": "omni_upsampler_360p", "1080p": "veo_3_1_upsampler_1080p",
                      "4k": "veo_3_1_upsampler_4k"}
IMAGE_UPSCALE = {"2k": 1, "4k": 2}


class FlowError(RuntimeError):
    pass


def config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def ego_calls(project: str, calls: list[dict]) -> list[dict]:
    """Run batchexecute calls in the ego tab; each call: {rpcid, body, action|None, path?}."""
    STATE.mkdir(parents=True, exist_ok=True)
    # One shared ego tab: callers from several agents take turns.
    with open(STATE / "ego.lock", "w") as lock, tempfile.TemporaryDirectory() as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX)
        job = Path(tmp) / "job.json"
        cfg = config()
        job.write_text(json.dumps({"project": project, "calls": calls,
                                   "tab": cfg.get("tab_name", DEFAULT_TAB)}))
        script = NODE_TEMPLATE.read_text().replace("__JOB_PATH__", str(job))
        proc = subprocess.run([cfg.get("ego_bin", "ego-browser"), "nodejs"], input=script, text=True,
                              capture_output=True, timeout=900)
    # ego-browser may route console output to either stream.
    lines = [l.strip() for l in (proc.stdout + "\n" + proc.stderr).splitlines()
             if l.strip().startswith("FLOWAPI_RESULT ")]
    if not lines:
        tail = (proc.stderr or proc.stdout).strip()[-1500:]
        raise FlowError(f"ego bridge failed (exit {proc.returncode}): {tail}")
    out = json.loads(lines[-1][len("FLOWAPI_RESULT "):])
    if "error" in out:
        raise FlowError(out["error"])
    return out["results"]


READS = {"nzlxg", "HTrJv", "Zzl0ze", "jwpduf", "as29s"}


def one(project: str, rpcid: str, body: str, action: str | None = None,
        path: str | None = None) -> str:
    # Only reads are retried: a write whose reply was lost may already have been billed.
    for attempt in range(4 if rpcid in READS else 1):
        res = ego_calls(project, [{"rpcid": rpcid, "body": body, "action": action, "path": path}])[0]
        if res["status"] != 0 or attempt == 3 or rpcid not in READS:
            break
        time.sleep(5)
    if res["status"] != 200:
        raise FlowError(f"{rpcid} answered HTTP {res['status']}: {res['text'][:300]}")
    errors = [e for e in rpc_errors(res["text"]) if e.rpcid == rpcid]
    if errors and not any(r == rpcid and p for r, p in parse_frames(res["text"])):
        e = errors[0]
        raise FlowError(f"Flow refused {rpcid}: code {e.code} {list(e.reasons)} (not billed)")
    return res["text"]


def frame(text: str, rpcid: str):
    frames = [p for rid, p in parse_frames(text) if rid == rpcid]
    return frames[0] if frames else None


def record(entry: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), **entry},
                           ensure_ascii=False) + "\n")


def save_bytes(data: bytes, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if data[:3] == b"\xff\xd8\xff":
        dest = dest.with_suffix(".jpg")
    elif data[:4] == b"\x89PNG":
        dest = dest.with_suffix(".png")
    dest.write_bytes(data)
    return dest


def download(url: str, dest: Path) -> Path:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=300) as r:
                data = r.read()
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
    return save_bytes(data, dest)


def ctx(project: str) -> list:
    return [None, 22, None, None, None, project, None, None, None, None, [RC, 1]]


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


# --- account -----------------------------------------------------------------------------

def balance(project: str) -> tuple[int, int]:
    """(credits, plan tier); tier 3 is the Ultra price column of the model catalog."""
    payload = frame(one(project, "nzlxg", build_rpc_body("nzlxg", [], AT)), "nzlxg")
    tier = payload[3] if isinstance(payload, list) and len(payload) > 3 else None
    return CreditsInfo.from_nzlxg(payload).credits, tier


def catalog(project: str, refresh: bool = False) -> dict[str, dict]:
    """Video model keys Flow offers now: key -> {cost per tier, duration}."""
    cache = STATE / "catalog.json"
    if not refresh and cache.exists() and time.time() - cache.stat().st_mtime < CATALOG_TTL_S:
        return json.loads(cache.read_text())
    payload = frame(one(project, "HTrJv", build_rpc_body("HTrJv", [], AT)), "HTrJv")
    out: dict[str, dict] = {}

    def walk(x):
        if isinstance(x, list):
            if len(x) > 16 and isinstance(x[0], str) and isinstance(x[4], list):
                cost = {}
                for c in x[4]:
                    try:
                        cost[str(c[0])] = c[1][0][1]
                    except (TypeError, IndexError):
                        pass
                out[x[0]] = {"cost": cost, "duration": x[16]}
                return
            for y in x:
                walk(y)

    walk(payload)
    if not out:
        raise FlowError("could not read Flow's model catalog")
    STATE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def video_key(model: str, mode: str, duration: int, resolution: str) -> str:
    """mode: t2v, i2v (start frame), fl (start + end frame), r2v (references), extend."""
    if model == "omni":
        wire = {"t2v": "t2v", "i2v": "i2v", "fl": "i2v_fl", "r2v": "r2v", "extend": "extend"}[mode]
        return f"macaron_cookie_{wire}_{duration}s" + ("_360p" if resolution == "360p" else "")
    if model == "veo-lite":
        if resolution != "720p":
            raise FlowError("veo-lite only renders 720p (upscale afterwards for 1080p/4K)")
        if mode == "extend":
            raise FlowError("Flow extends clips with Omni only: use --model omni")
        if mode == "r2v":
            if duration != 8:
                raise FlowError("veo-lite reference video is 8 s only")
            return "veo_3_1_r2v_lite"
        if duration == 8:
            return {"t2v": "veo_3_1_t2v_lite", "i2v": "veo_3_1_i2v_lite",
                    "fl": "veo_3_1_interpolation_lite"}[mode]
        return {"t2v": f"veo_3_1_t2v_lite_{duration}s", "i2v": f"veo_3_1_i2v_s_lite_{duration}s",
                "fl": f"veo_3_1_i2v_s_lite_{duration}s_fl"}[mode]
    raise FlowError(f"unknown video model {model!r}")


def quote(project: str, key: str) -> int:
    _, tier = balance(project)
    entry = catalog(project).get(key) or catalog(project, refresh=True).get(key)
    if entry is None:
        raise FlowError(f"Flow does not offer {key} right now; run `flowapi models`")
    cost = entry["cost"].get(str(tier))
    if cost is None:
        raise FlowError(f"{key} is not available on this plan (tier {tier})")
    return cost


# --- media ---------------------------------------------------------------------------------

def image_size(path: Path) -> tuple[int, int] | None:
    """Pixel size for the frame crop; None lets Flow use the whole image."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        pass
    try:
        out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                             capture_output=True, text=True, timeout=30).stdout.split()
        return int(out[out.index("pixelWidth:") + 1]), int(out[out.index("pixelHeight:") + 1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def upload(project: str, path: Path) -> tuple[str, tuple[int, int], str]:
    """Upload a local image; (media id, (width, height), display name)."""
    data = path.read_bytes()
    mime = MIME.get(data[:3])
    if mime is None:
        raise FlowError(f"{path} is not a JPEG, PNG or WebP image")
    name = f"{path.stem}-{secrets.token_hex(4)}{path.suffix}"
    body = build_maseq_body(project_id=project, recaptcha_token=RC, at_token=AT, image_bytes=data,
                            mime=mime, display_name=name,
                            request_ids=(str(uuid.uuid4()).upper(), str(uuid.uuid4()).upper()))
    media = _first_uuid(one(project, "maseQ", body, "UPLOAD_IMAGE"))
    if media is None:
        raise FlowError("upload returned no media id")
    return media, image_size(path), name


def media_ref(project: str, arg: str) -> tuple[str, tuple[int, int] | None, str]:
    """A local image file (uploaded) or a Flow media id already in the project."""
    if UUID_RE.match(arg):
        return arg.lower(), None, arg.lower()
    path = Path(arg).expanduser()
    if not path.is_file():
        raise FlowError(f"{arg} is neither an image file nor a Flow media id")
    return upload(project, path)


def frame_crop(size: tuple[int, int] | None, slot: int) -> list:
    return centred_crop(*size, aspect_slot=slot) if size else [None, None, 1, 1]


def clip_info(project: str, media_id: str) -> dict:
    """A clip's current workflow, aspect slot, length and model, from the project listing."""
    body = build_rpc_body("Zzl0ze", [f"projects/{project}", None, None, None, [1]], AT)
    payload = frame(one(project, "Zzl0ze", body), "Zzl0ze")
    wf = current_workflow(payload, media_id)
    if wf is None:
        raise FlowError(f"media {media_id} is not in project {project}")
    rec = find_record(payload, (0, wf))
    key, slot = _at(rec, 5, 6, 1, 0, 0), _at(rec, 5, 6, 1, 0, 4)
    seconds = _at(rec, 7, 1, 2, 0)
    if not isinstance(seconds, int):
        m = re.search(r"_(\d+)s(?:_|$)", key or "")
        seconds = int(m.group(1)) if m else 8
    return {"workflow": wf, "slot": slot if slot in (1, 2) else 2, "seconds": seconds, "key": key}


# --- generation ----------------------------------------------------------------------------

def image(project: str, prompt: str, model: str, aspect: str, count: int, refs: list[str],
          out: Path) -> list[dict]:
    references = tuple((m, name) for m, _, name in (media_ref(project, r) for r in refs))
    req = GenerateImageRequest(prompt=prompt, model=IMAGE_MODELS[model],
                               aspect=ASPECTS[aspect], count=count)
    body = build_ogiz0b_body(
        prompt=prompt, model=IMAGE_WIRE_MODELS[req.model], project_id=project,
        recaptcha_token=RC, at_token=AT, batch_id=str(uuid.uuid4()).upper(),
        entry_seeds=tuple(1 + secrets.randbelow(2**31 - 1) for _ in range(count)),
        aspect=req.aspect, references=references,
    )
    text = one(project, "ogiZ0b", body, "IMAGE_GENERATION")
    s = stamp()
    return [{"file": str(download(img.fife_url, out / f"{s}-{model}-{i + 1}.png")),
             "media_id": img.media_name}
            for i, img in enumerate(ogiz0b_reply_images(text, req))]


def _video_body(rpcid: str, item: list, project: str) -> str:
    # Flow's page sends batch tail [id, 2] on nprQif / MZZa6b / fZytfe (captured 2026-12-11).
    return build_rpc_body(rpcid, [[item], ctx(project), [str(uuid.uuid4()).upper(), 2]], AT)


def video(project: str, prompt: str, key: str, aspect: str, start: str | None, end: str | None,
          refs: list[str], out: Path, timeout_s: float) -> dict:
    ids = (str(uuid.uuid4()).upper(), str(uuid.uuid4()).upper())
    slot = VIDEO_SLOT[aspect]
    text_input = [None, None, [[[prompt]]]]
    if refs:
        rpcid = "MZZa6b"
        media = [media_ref(project, r)[0] for r in refs]
        item = [text_input, [[None, m] for m in media], key, slot, None, [None, None, None, None, *ids]]
        body = _video_body(rpcid, item, project)
    elif end is not None:
        rpcid = "nprQif"
        s_id, s_size, _ = media_ref(project, start)
        e_id, e_size, _ = media_ref(project, end)
        item = [text_input, key, slot, None,
                [None, s_id, None, None, None, frame_crop(s_size, slot)],
                [None, e_id, None, None, None, frame_crop(e_size, slot)],
                [None, None, None, None, *ids]]
        body = _video_body(rpcid, item, project)
    elif start is not None:
        rpcid = "eb1hJf"
        s_id, s_size, _ = media_ref(project, start)
        body = build_i2v_body(prompt=prompt, wire_key=key, aspect_slot=slot, start_media_id=s_id,
                              crop=frame_crop(s_size, slot), project_id=project,
                              recaptcha_token=RC, at_token=AT, request_ids=ids,
                              batch_id=str(uuid.uuid4()).upper())
    else:
        rpcid = "YhhmEf"
        body = build_t2v_body(prompt=prompt, wire_key=key, aspect_slot=slot, duration=None,
                              project_id=project, recaptcha_token=RC, at_token=AT,
                              request_ids=ids, batch_id=str(uuid.uuid4()).upper())
    return submit_video(project, rpcid, body, key, out, timeout_s)


def extend(project: str, media_id: str, prompt: str, key: str, out: Path, timeout_s: float) -> dict:
    info = clip_info(project, media_id)
    item = [[None, info["workflow"], 0, info["seconds"] * FPS], [None, None, [[[prompt]]]],
            key, info["slot"], None, [None, media_id, None, None, str(uuid.uuid4()).upper()]]
    return submit_video(project, "fZytfe", _video_body("fZytfe", item, project), key, out,
                        timeout_s, path=f"/project/{project}/edit/{media_id}")


def submit_video(project: str, rpcid: str, body: str, key: str, out: Path, timeout_s: float,
                 path: str | None = None) -> dict:
    text = one(project, rpcid, body, "VIDEO_GENERATION", path)
    submitted = generation_record(rpcid, frame(text, rpcid))
    wf = submitted.workflow_id
    print(f"submitted {key} workflow {wf}", file=sys.stderr, flush=True)
    try:
        return collect(project, wf, key, out, timeout_s)
    except Exception as exc:
        # Past the submit Flow may already have billed and made the clip: never resubmit.
        raise FlowError(f"{exc}; the clip may already exist, fetch it with "
                        f"`flowapi fetch {wf}` instead of generating again") from exc


def poll(project: str, wf: str, timeout_s: float = 900):
    deadline = time.monotonic() + timeout_s
    while True:
        text = one(project, "jwpduf", build_rpc_body("jwpduf", [None, None, [[wf]]], AT))
        rec = existing_record(text, "jwpduf", wf) or failed_record(text, "jwpduf", wf)
        if rec is not None and rec.is_failed:
            raise FlowError(f"{wf} failed: {rec.failure_message}")
        if rec is not None and rec.is_done:
            return rec
        if time.monotonic() > deadline:
            raise FlowError(f"{wf} not finished after {timeout_s:.0f}s; it may still land in Flow")
        time.sleep(10)


def collect(project: str, wf: str, key: str, out: Path, timeout_s: float = 900) -> dict:
    rec = poll(project, wf, timeout_s)
    url = original_video_url(one(project, "as29s", build_rpc_body("as29s", [wf], AT)), wf)
    if not url:
        raise FlowError(f"no mp4 url for workflow {wf}")
    f = download(url, out / f"{stamp()}-{key}.mp4")
    return {"file": str(f), "media_id": rec.media_id, "workflow": wf}


def upscale_video(project: str, media_id: str, scale: str, out: Path) -> dict:
    info = clip_info(project, media_id)
    src = UpscaleSource(media_id, info["workflow"], scale, info["slot"])
    derived = _expected_id(src)
    text = one(project, "jwpduf", build_rpc_body("jwpduf", [None, None, [[derived]]], AT))
    rec = existing_record(text, "jwpduf", derived)
    if rec is None or rec.is_failed:
        body = build_rpc_body("p0UkFb", upscale_payload(src, project, RC), AT)
        reply = one(project, "p0UkFb", body, "VIDEO_GENERATION", f"/project/{project}/edit/{media_id}")
        if scale == "4k":
            derived = _derived_id(reply, info["workflow"]) or derived
        print(f"submitted {scale} upscale {derived}", file=sys.stderr, flush=True)
    try:
        result = collect(project, derived, f"upscale-{scale}", out, 900)
    except Exception as exc:
        raise FlowError(f"{exc}; rerun the same upscale command to pick it up (it is not "
                        f"submitted twice)") from exc
    return {**result, "source": media_id}


def upscale_image(project: str, media_id: str, scale: str, out: Path) -> dict:
    body = build_rpc_body("SPrCad", [media_id, IMAGE_UPSCALE[scale], ctx(project)], AT)
    b64 = sprcad_image_b64(one(project, "SPrCad", body, "IMAGE_GENERATION"))
    if b64 is None:
        raise FlowError("Flow's image upscale returned no image")
    data = decode_upscaled_image(b64, scale.upper())
    return {"file": str(save_bytes(data, out / f"{stamp()}-upscale-{scale}.png")), "source": media_id}


def models(project: str) -> list[dict]:
    _, tier = balance(project)
    rows = []
    for key, e in sorted(catalog(project, refresh=True).items()):
        cost = e["cost"].get(str(tier))
        if cost is None or "low_priority" in key:
            continue
        if key.startswith("macaron_cookie_"):
            m = re.match(r"macaron_cookie_(t2v|i2v_fl|i2v|r2v|extend)_(\d+)s(_360p)?$", key)
            if not m:
                continue
            mode = {"i2v_fl": "fl"}.get(m.group(1), m.group(1))
            rows.append({"model": "omni", "mode": mode, "seconds": int(m.group(2)),
                         "resolution": "360p" if m.group(3) else "720p", "credits": cost})
        elif key.startswith("veo_3_1_") and "upsampler" not in key:
            mode = ("fl" if key.endswith("_fl") or "interpolation" in key else
                    "r2v" if "r2v" in key else "i2v" if "i2v" in key else "t2v")
            rows.append({"model": "veo-lite", "mode": mode, "seconds": e["duration"],
                         "resolution": "720p", "credits": cost})
        elif key in VIDEO_UPSCALE_KEYS.values():
            scale = next(k for k, v in VIDEO_UPSCALE_KEYS.items() if v == key)
            rows.append({"model": "upscale", "mode": "video", "seconds": None,
                         "resolution": scale, "credits": cost})
    return sorted(rows, key=lambda r: (r["model"], r["mode"], r["resolution"], r["seconds"] or 0))


def guarded(project: str, key: str, max_credits: int, quote_only: bool) -> int | dict:
    price = quote(project, key)
    if quote_only:
        return {"key": key, "credits": price}
    if price > max_credits:
        raise FlowError(f"{key} costs {price} credits, above --max-credits {max_credits}; nothing sent")
    return price


def add_spend_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--max-credits", type=int, default=DEFAULT_MAX_CREDITS,
                   help=f"refuse when Flow's price is higher (default {DEFAULT_MAX_CREDITS})")
    p.add_argument("--quote", action="store_true", help="print the price only, send nothing")


def main() -> None:
    cfg = config()
    ap = argparse.ArgumentParser(prog="flowapi", description=__doc__.splitlines()[0])
    ap.add_argument("--project", default=cfg.get("project"), help="Flow project id")
    ap.add_argument("--out", type=Path, default=Path(cfg.get("out", OUT_DIR)).expanduser())
    ap.add_argument("--agent", default="unknown", help="who is calling, for the ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("credits", help="video credit balance")
    sub.add_parser("models", help="video settings Flow offers this plan, with credit prices")
    fe = sub.add_parser("fetch", help="download a submitted video by workflow id (no new charge)")
    fe.add_argument("workflow")
    pc = sub.add_parser("new-project", help="create a project and make it the default")
    pc.add_argument("title")
    im = sub.add_parser("image", help="text to image, or image to image with --ref; no credits")
    im.add_argument("prompt")
    im.add_argument("--model", default="nano3", choices=IMAGE_MODELS)
    im.add_argument("--aspect", default="9:16", choices=ASPECTS)
    im.add_argument("-n", "--count", type=int, default=1, choices=range(1, 5))
    im.add_argument("--ref", action="append", default=[],
                    help="reference image file or Flow media id (repeatable)")
    vd = sub.add_parser("video", help="text / start frame / start+end frame / reference video")
    vd.add_argument("prompt")
    vd.add_argument("--model", default="omni", choices=["omni", "veo-lite"],
                    help="omni = Omni 1.2 Flash (3-15 s, 720p/360p); veo-lite = Veo 3.1 Lite (4/6/8 s, 720p)")
    vd.add_argument("--start", help="start frame: image file or Flow media id")
    vd.add_argument("--end", help="end frame (needs --start): image file or Flow media id")
    vd.add_argument("--ref", action="append", default=[],
                    help="reference image for reference-to-video (repeatable, up to 3)")
    vd.add_argument("--duration", type=int, default=8)
    vd.add_argument("--resolution", default="720p", choices=["720p", "360p"])
    vd.add_argument("--aspect", default="9:16", choices=list(VIDEO_SLOT))
    add_spend_args(vd)
    vd.add_argument("--timeout", type=float, default=900)
    ex = sub.add_parser("extend", help="continue a clip in the project (Omni, 3-10 s added)")
    ex.add_argument("media_id", help="the clip's Flow media id (from a video result)")
    ex.add_argument("prompt")
    ex.add_argument("--duration", type=int, default=4)
    ex.add_argument("--resolution", default="720p", choices=["720p", "360p"])
    add_spend_args(ex)
    ex.add_argument("--timeout", type=float, default=900)
    uv = sub.add_parser("upscale-video", help="1080p (free) / 4K (paid) / 720p (from 360p, free)")
    uv.add_argument("media_id")
    uv.add_argument("--to", default="1080p", choices=list(VIDEO_UPSCALE_KEYS))
    add_spend_args(uv)
    ui = sub.add_parser("upscale-image", help="2K / 4K image upscale (free)")
    ui.add_argument("media_id")
    ui.add_argument("--to", default="2k", choices=list(IMAGE_UPSCALE))
    a = ap.parse_args()
    if not a.project:
        sys.exit(f"no Flow project: pass --project, run `flowapi new-project`, or set it in {CONFIG}")
    try:
        if a.cmd == "new-project":
            payload = ["projects/*", [None, [a.title]], [None, 22]]
            pid = (frame(one(a.project, "jHPbke", build_rpc_body("jHPbke", payload, AT)), "jHPbke")
                   or [None])[0]
            if not pid:
                raise FlowError("project create returned no id")
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps({**cfg, "project": pid}, indent=2) + "\n")
            result = {"project": pid, "url": f"https://flow.google.com/project/{pid}"}
        elif a.cmd == "fetch":
            result = collect(a.project, a.workflow, "video", a.out)
        elif a.cmd == "credits":
            credits, tier = balance(a.project)
            result = {"credits": credits, "tier": tier}
        elif a.cmd == "models":
            result = {"video": models(a.project), "image": list(IMAGE_MODELS),
                      "image_upscale": {"2k": 0, "4k": 0}}
        elif a.cmd == "image":
            result = {"images": image(a.project, a.prompt, a.model, a.aspect, a.count, a.ref, a.out)}
            record({"agent": a.agent, "kind": "image-edit" if a.ref else "image", "model": a.model,
                    "credits": 0, **result})
        elif a.cmd == "upscale-image":
            result = upscale_image(a.project, a.media_id, a.to, a.out)
            record({"agent": a.agent, "kind": f"upscale-image-{a.to}", "credits": 0, **result})
        else:
            if a.cmd == "video":
                if a.end and not a.start:
                    raise FlowError("--end needs --start")
                if a.ref and a.start:
                    raise FlowError("--ref (reference video) cannot be combined with --start/--end")
                if len(a.ref) > 3:
                    raise FlowError("at most 3 --ref images")
                mode = "r2v" if a.ref else "fl" if a.end else "i2v" if a.start else "t2v"
                key = video_key(a.model, mode, a.duration, a.resolution)
            elif a.cmd == "extend":
                mode, key = "extend", video_key("omni", "extend", a.duration, a.resolution)
            else:
                mode, key = f"upscale-{a.to}", VIDEO_UPSCALE_KEYS[a.to]
            price = guarded(a.project, key, a.max_credits, a.quote)
            if isinstance(price, dict):
                result = price
            else:
                before, _ = balance(a.project)
                if a.cmd == "video":
                    r = video(a.project, a.prompt, key, a.aspect, a.start, a.end, a.ref, a.out, a.timeout)
                elif a.cmd == "extend":
                    r = extend(a.project, a.media_id, a.prompt, key, a.out, a.timeout)
                else:
                    r = upscale_video(a.project, a.media_id, a.to, a.out)
                after, _ = balance(a.project)
                result = {**r, "key": key, "quoted": price,
                          "credits_before": before, "credits_after": after}
                record({"agent": a.agent, "kind": mode, "spent": before - after, **result})
    except FlowError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
