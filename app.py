#!/usr/bin/env python3
"""
Corta Aí — MVP de clipes automáticos a partir de vídeos do YouTube.

Fluxo:
  1. Recebe a URL de um vídeo público do YouTube.
  2. Baixa o vídeo (até 720p) e as legendas com yt-dlp.
  3. Analisa a transcrição e pontua os trechos com maior potencial
     (frases de impacto, perguntas, palavras-gatilho, ritmo de fala).
     Sem legenda, usa os picos de energia do áudio.
  4. Corta os melhores trechos em vertical 9:16 com fundo desfocado
     e legenda queimada (FFmpeg), prontos para Shorts/Reels/TikTok.

Sem dependências além de yt-dlp + ffmpeg. Rode:  python3 app.py
"""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import wave
from array import array
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "jobs"
STATIC = BASE / "public"
DATA.mkdir(parents=True, exist_ok=True)

PORT = int(os.environ.get("PORT", "8765"))
MAX_DURATION = 2 * 60 * 60  # MVP: vídeos de até 2 horas
YT_DLP = shutil.which("yt-dlp") or str(BASE / ".venv" / "bin" / "yt-dlp")
# O YouTube exige resolver um desafio JS; usa Node/Deno se estiver instalado.
JS_RUNTIME = shutil.which("node") and "node" or shutil.which("deno") and "deno"
YT_EXTRA = ["--js-runtimes", JS_RUNTIME] if JS_RUNTIME else []

JOBS = {}
JOBS_LOCK = threading.Lock()

YOUTUBE_RE = re.compile(
    r"^https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)/.+",
    re.IGNORECASE,
)

# Palavras que costumam marcar um trecho "clipável" (PT + EN)
HOOK_WORDS = {
    "nunca", "sempre", "segredo", "verdade", "mentira", "erro", "erros",
    "dinheiro", "milhão", "milhões", "grátis", "incrível", "absurdo",
    "polêmica", "treta", "medo", "perigo", "cuidado", "atenção", "olha",
    "escuta", "presta", "imagina", "pensa", "porque", "motivo", "razão",
    "história", "aconteceu", "descobri", "aprendi", "ninguém", "todo",
    "mundo", "melhor", "pior", "primeiro", "último", "único", "errado",
    "certo", "problema", "solução", "dica", "truque", "jeito", "forma",
    "never", "always", "secret", "truth", "money", "mistake", "wrong",
    "best", "worst", "first", "only", "nobody", "everybody", "amazing",
    "crazy", "story", "happened", "learned", "because", "reason",
    "problem", "important", "remember", "imagine", "think", "believe",
}
FILLER = {"né", "tipo", "assim", "então", "aí", "uh", "um", "ah", "é", "e", "o", "a"}


# ---------------------------------------------------------------- utilidades

def run(cmd, cwd=None, timeout=1800):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError("\n".join(tail) or f"comando falhou: {cmd[0]}")
    return proc.stdout


def fmt_time(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def save_job(job):
    d = DATA / job["id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")


def update_job(job, **kw):
    with JOBS_LOCK:
        job.update(kw)
        save_job(job)


# ---------------------------------------------------------------- legendas

def parse_vtt(path):
    """Lê um .vtt e devolve segmentos limpos [{start,end,text}]."""
    raw = Path(path).read_text(encoding="utf-8", errors="ignore")
    cues = []
    blocks = re.split(r"\n\s*\n", raw)
    time_re = re.compile(
        r"(\d+):(\d+):(\d+)[.,](\d+)\s*-->\s*(\d+):(\d+):(\d+)[.,](\d+)"
    )
    for block in blocks:
        m = time_re.search(block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        # Descarta o resto da linha de tempo (ex.: "align:start position:0%")
        rest = block[m.end():]
        text = rest.split("\n", 1)[1] if "\n" in rest else ""
        text = re.sub(r"<[^>]+>", " ", text)          # tags de tempo/cor
        text = text.replace("&gt;", " ").replace("&lt;", " ").replace("&amp;", "&")
        text = re.sub(r"\[[^\]]*\]", " ", text)       # [música], [aplausos]…
        text = text.replace(">>", " ")
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            cues.append({"start": start, "end": end, "text": text})

    # Legenda automática do YouTube é "rolante": cada cue repete o anterior.
    segments = []
    for cue in cues:
        if segments:
            prev = segments[-1]
            if cue["text"] == prev["text"]:
                prev["end"] = cue["end"]
                continue
            if cue["text"].startswith(prev["text"]):
                prev["text"] = cue["text"]
                prev["end"] = cue["end"]
                continue
            if prev["text"].endswith(cue["text"]):
                continue
        segments.append(dict(cue))
    return segments


def pick_subtitle(job_dir):
    vtts = sorted(job_dir.glob("source*.vtt"))
    if not vtts:
        return None
    def rank(p):
        name = p.name.lower()
        lang = 0 if (".pt" in name) else 1 if (".en" in name) else 2
        return (lang, len(name))
    return sorted(vtts, key=rank)[0]


# ---------------------------------------------------------------- pontuação

def score_window(text, dur, start, video_dur):
    words = re.findall(r"[\wÀ-ÿ']+", text.lower())
    if len(words) < 12:
        return -1
    wps = len(words) / max(dur, 1)
    score = 0.0
    # Ritmo de fala saudável para clipe: ~2 a 3 palavras/seg
    score += 30 - min(abs(wps - 2.5) * 14, 30)
    hooks = sum(1 for w in words if w in HOOK_WORDS)
    score += min(hooks * 4.5, 32)
    score += min(text.count("?") * 7, 14)
    score += min(text.count("!") * 5, 10)
    score += min(len(re.findall(r"\d+", text)) * 3, 9)
    # Frases completas (termina com pontuação) clipam melhor
    if text.rstrip().endswith((".", "!", "?")):
        score += 6
    filler_ratio = sum(1 for w in words if w in FILLER) / len(words)
    score -= filler_ratio * 35
    # Evita abertura/encerramento (vinheta, "se inscreve", créditos)
    if video_dur > 180:
        if start < video_dur * 0.03:
            score -= 12
        if start > video_dur * 0.94:
            score -= 12
    return score


def select_from_transcript(segments, video_dur, count, target_dur):
    candidates = []
    for seg in segments:
        start = seg["start"]
        end_target = start + target_dur
        if end_target > video_dur + 2:
            break
        window = [s for s in segments if s["start"] >= start - 0.1 and s["start"] < end_target]
        if not window:
            continue
        end = min(max(window[-1]["end"], end_target - 6), video_dur)
        if end - start < target_dur * 0.55:
            continue
        text = " ".join(s["text"] for s in window)
        score = score_window(text, end - start, start, video_dur)
        if score > 0:
            candidates.append({"start": start, "end": end, "text": text, "raw": score})
    return pick_non_overlapping(candidates, count)


def select_from_audio(source, job_dir, video_dur, count, target_dur):
    """Sem legenda: pontua pela energia/variação do áudio (risada, grito, ênfase)."""
    wav = job_dir / "audio.wav"
    run(["ffmpeg", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "8000",
         str(wav)], timeout=600)
    with wave.open(str(wav)) as w:
        rate, n = w.getframerate(), w.getnframes()
        frames = array("h")
        frames.frombytes(w.readframes(n))
    per_sec = []
    for sec in range(int(video_dur)):
        chunk = frames[sec * rate:(sec + 1) * rate]
        if not chunk:
            per_sec.append(0.0)
            continue
        rms = math.sqrt(sum(x * x for x in chunk) / len(chunk))
        per_sec.append(rms)
    candidates = []
    step = 5
    for start in range(0, max(int(video_dur - target_dur), 1), step):
        window = per_sec[start:start + target_dur]
        if len(window) < target_dur * 0.6:
            continue
        mean = sum(window) / len(window)
        peak = max(window)
        variance = sum((x - mean) ** 2 for x in window) / len(window)
        raw = mean / 90 + peak / 260 + math.sqrt(variance) / 120
        candidates.append({"start": float(start), "end": float(start + target_dur),
                           "text": "", "raw": raw})
    wav.unlink(missing_ok=True)
    return pick_non_overlapping(candidates, count)


def pick_non_overlapping(candidates, count):
    chosen = []
    for cand in sorted(candidates, key=lambda c: -c["raw"]):
        overlap = any(
            min(cand["end"], c["end"]) - max(cand["start"], c["start"])
            > 0.12 * (cand["end"] - cand["start"])
            for c in chosen
        )
        if not overlap:
            chosen.append(cand)
        if len(chosen) >= count:
            break
    if chosen:
        top = max(c["raw"] for c in chosen) or 1
        for i, c in enumerate(sorted(chosen, key=lambda c: -c["raw"])):
            c["score"] = int(max(62, min(98, 62 + 36 * (c["raw"] / top) - i * 1.5)))
    return sorted(chosen, key=lambda c: -c["raw"])


def make_title(text, fallback):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = [s.strip(" .") for s in sentences if len(s.split()) >= 4]
    if not sentences:
        return fallback
    best = max(sentences, key=lambda s: sum(1 for w in s.lower().split()
                                            if w.strip(".,!?") in HOOK_WORDS)
               + min(len(s.split()), 12) / 12)
    best = best[0].upper() + best[1:]
    return best[:90] + ("…" if len(best) > 90 else "")


def make_hashtags(text):
    tags = ["#shorts", "#cortes", "#viral"]
    found = []
    for w in re.findall(r"[\wÀ-ÿ]{4,}", text.lower()):
        if w in HOOK_WORDS and w not in found:
            found.append(w)
    return " ".join(tags + [f"#{w}" for w in found[:3]])


# ---------------------------------------------------------------- corte

def ass_time(sec):
    sec = max(sec, 0)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(path, segments, clip_start, clip_end):
    """Legenda queimada em blocos curtos de até 4 palavras."""
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 720", "PlayResY: 1280", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        "Style: Clip,Noto Sans,56,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,5,2,2,40,40,210,1", "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for seg in segments:
        if seg["end"] < clip_start or seg["start"] > clip_end:
            continue
        words = seg["text"].split()
        if not words:
            continue
        seg_dur = max(seg["end"] - seg["start"], 0.4)
        chunks = [words[i:i + 4] for i in range(0, len(words), 4)]
        for i, chunk in enumerate(chunks):
            t0 = seg["start"] + seg_dur * (i / len(chunks)) - clip_start
            t1 = seg["start"] + seg_dur * ((i + 1) / len(chunks)) - clip_start
            text = " ".join(chunk).replace("{", "").replace("}", "").replace("\\", "")
            if t1 > 0:
                lines.append(
                    f"Dialogue: 0,{ass_time(max(t0, 0))},{ass_time(t1)},Clip,,0,0,0,,{text}"
                )
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def has_audio(source):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
         "stream=index", "-of", "csv=p=0", str(source)],
        capture_output=True, text=True)
    return bool(out.stdout.strip())


def cut_clip(source, job_dir, idx, clip, segments, burn_captions):
    dur = clip["end"] - clip["start"]
    out_name = f"clipe-{idx}.mp4"
    vf = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=720:1280:force_original_aspect_ratio=increase,"
        "crop=720:1280,gblur=sigma=42,eq=brightness=-0.18:saturation=1.1[bgb];"
        "[fg]scale=720:1280:force_original_aspect_ratio=decrease[fgc];"
        "[bgb][fgc]overlay=(W-w)/2:(H-h)/2,fps=30"
    )
    if burn_captions and segments:
        ass_name = f"clipe-{idx}.ass"
        write_ass(job_dir / ass_name, segments, clip["start"], clip["end"])
        vf += f",subtitles={ass_name}"
    vf += "[v]"
    cmd = ["ffmpeg", "-y", "-ss", f"{clip['start']:.2f}", "-i", str(source),
           "-t", f"{dur:.2f}", "-filter_complex", vf, "-map", "[v]"]
    if has_audio(source):
        cmd += ["-map", "0:a", "-c:a", "aac", "-b:a", "128k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_name]
    run(cmd, cwd=job_dir, timeout=900)

    thumb_name = f"clipe-{idx}.jpg"
    run(["ffmpeg", "-y", "-ss", "1", "-i", out_name, "-frames:v", "1",
         "-vf", "scale=360:-2", thumb_name], cwd=job_dir, timeout=120)
    return out_name, thumb_name


# ---------------------------------------------------------------- pipeline

def process_job(job):
    job_dir = DATA / job["id"]
    try:
        update_job(job, status="downloading", progress=8,
                   message="Buscando informações do vídeo…")
        info = json.loads(run([
            YT_DLP, "--no-playlist", "--skip-download", "--dump-json",
            "--socket-timeout", "30", *YT_EXTRA, job["url"],
        ], timeout=300))
        if info.get("is_live"):
            raise RuntimeError("Essa live ainda está ao vivo. Use o link da gravação (VOD) quando ela terminar.")
        video_dur = float(info.get("duration") or 0)
        if video_dur > MAX_DURATION:
            raise RuntimeError("Vídeo com mais de 2 horas — no MVP o limite é 2h.")
        update_job(job, title=info.get("title") or "Vídeo sem título",
                   channel=info.get("channel") or info.get("uploader") or "",
                   duration=video_dur, thumbnail=info.get("thumbnail") or "",
                   progress=15, message="Baixando vídeo e legendas…")

        run([
            YT_DLP, "--no-playlist", "--socket-timeout", "30", *YT_EXTRA,
            # H.264 primeiro: os formatos AV1/VP9 às vezes voltam 403 do YouTube.
            "-f", "bv*[height<=720][vcodec^=avc1]+ba[ext=m4a]"
                  "/bv*[height<=720][ext=mp4]+ba[ext=m4a]"
                  "/bv*[height<=720]+ba/b[height<=720]/b",
            "--merge-output-format", "mp4",
            "-o", "source.%(ext)s", job["url"],
        ], cwd=job_dir, timeout=1800)

        # Legendas em passo separado e opcional: se o YouTube limitar
        # (429), seguimos sem legenda usando a análise de áudio.
        try:
            run([
                YT_DLP, "--no-playlist", "--skip-download",
                "--socket-timeout", "30", *YT_EXTRA,
                "--write-subs", "--write-auto-subs",
                "--sub-langs", "pt.*,en.*", "--sub-format", "vtt",
                "-o", "source.%(ext)s", job["url"],
            ], cwd=job_dir, timeout=300)
        except Exception:
            pass

        source = next((p for p in job_dir.glob("source.*")
                       if p.suffix in (".mp4", ".mkv", ".webm")), None)
        if not source:
            raise RuntimeError("Não consegui baixar o vídeo. Confira se o link é público.")

        update_job(job, status="analyzing", progress=45,
                   message="IA analisando a transcrição e escolhendo os melhores momentos…")
        sub = pick_subtitle(job_dir)
        segments = parse_vtt(sub) if sub else []
        target = job["clip_duration"]
        if video_dur <= target + 5:
            chosen = [{"start": 0.0, "end": video_dur,
                       "text": " ".join(s["text"] for s in segments),
                       "raw": 1, "score": 90}]
        elif len(segments) >= 8:
            chosen = select_from_transcript(segments, video_dur,
                                            job["clip_count"], target)
        else:
            update_job(job, message="Vídeo sem legenda — analisando os picos do áudio…")
            chosen = select_from_audio(source, job_dir, video_dur,
                                       job["clip_count"], target)
        if not chosen:
            raise RuntimeError("Não encontrei trechos bons o suficiente nesse vídeo.")

        clips = []
        for i, clip in enumerate(chosen, 1):
            update_job(job, status="cutting",
                       progress=50 + int(45 * (i - 1) / len(chosen)),
                       message=f"Cortando clipe {i} de {len(chosen)} em vertical com legenda…")
            file_name, thumb_name = cut_clip(source, job_dir, i, clip, segments,
                                             job["captions"])
            title = make_title(clip["text"], f"Melhor momento {i} — {job['title']}")
            clips.append({
                "file": file_name, "thumb": thumb_name, "title": title,
                "score": clip.get("score", 80),
                "start": clip["start"], "end": clip["end"],
                "start_label": fmt_time(clip["start"]),
                "end_label": fmt_time(clip["end"]),
                "duration": round(clip["end"] - clip["start"], 1),
                "transcript": clip["text"][:600],
                "hashtags": make_hashtags(clip["text"]),
            })

        # Libera espaço: mantém só os clipes prontos.
        source.unlink(missing_ok=True)
        for vtt in job_dir.glob("source*.vtt"):
            vtt.unlink(missing_ok=True)
        update_job(job, status="done", progress=100, clips=clips,
                   has_captions=bool(segments),
                   message=f"Pronto! {len(clips)} clipes gerados.")
    except Exception as exc:  # noqa: BLE001 — erro vira mensagem pro usuário
        lines = [ln for ln in str(exc).splitlines()
                 if ln.strip() and not ln.startswith("WARNING")]
        msg = "\n".join(lines).strip() or str(exc).strip()
        if "403" in msg or "Forbidden" in msg:
            msg = ("O YouTube recusou o download desse vídeo (403). "
                   "Tente outro vídeo ou tente de novo em alguns minutos.")
        if "Sign in to confirm" in msg or "bot" in msg.lower():
            msg = ("O YouTube bloqueou o download desse vídeo (proteção anti-bot). "
                   "Tente outro vídeo ou um vídeo do seu próprio canal.")
        elif "Private video" in msg or "members-only" in msg:
            msg = "Esse vídeo é privado ou só para membros — só consigo clipar vídeos públicos."
        elif "timed out" in msg.lower() or "timeout" in msg.lower():
            msg = "A conexão com o YouTube demorou demais. Tente de novo em instantes."
        update_job(job, status="error", progress=100, message=msg[:500])


# ---------------------------------------------------------------- servidor

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        # O site pode estar hospedado em outro domínio (ex.: Vercel)
        # e chamar este servidor como API.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif path == "/api/health":
            self.send_json({"ok": True, "yt_dlp": Path(YT_DLP).exists() or bool(shutil.which("yt-dlp"))})
        elif path.startswith("/api/jobs/"):
            job_id = path.split("/")[-1]
            job = JOBS.get(job_id)
            if not job:
                saved = DATA / job_id / "job.json"
                if saved.exists():
                    job = json.loads(saved.read_text(encoding="utf-8"))
            self.send_json(job or {"error": "trabalho não encontrado"},
                           200 if job else 404)
        elif path.startswith("/files/"):
            self.serve_file(path)
        else:
            self.send_json({"error": "não encontrado"}, 404)

    def serve_file(self, path):
        parts = [unquote(p) for p in path.split("/") if p]
        if len(parts) != 3 or ".." in parts[1] or ".." in parts[2]:
            return self.send_json({"error": "arquivo inválido"}, 400)
        file_path = DATA / parts[1] / parts[2]
        if not file_path.exists() or file_path.suffix not in (".mp4", ".jpg"):
            return self.send_json({"error": "arquivo não encontrado"}, 404)
        size = file_path.stat().st_size
        ctype = "video/mp4" if file_path.suffix == ".mp4" else "image/jpeg"
        start, end = 0, size - 1
        range_header = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        length = end - start + 1
        self.send_response(206 if m else 200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        if "download" in self.path:
            self.send_header("Content-Disposition",
                             f'attachment; filename="{file_path.name}"')
        self.end_headers()
        with open(file_path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if urlparse(self.path).path != "/api/jobs":
            return self.send_json({"error": "não encontrado"}, 404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self.send_json({"error": "pedido inválido"}, 400)
        url = (payload.get("url") or "").strip()
        if not YOUTUBE_RE.match(url):
            return self.send_json(
                {"error": "Cole um link válido do YouTube (youtube.com ou youtu.be)."}, 400)
        job = {
            "id": uuid.uuid4().hex[:12],
            "url": url,
            "clip_count": max(1, min(int(payload.get("clip_count", 5)), 10)),
            "clip_duration": max(15, min(int(payload.get("clip_duration", 45)), 90)),
            "captions": bool(payload.get("captions", True)),
            "status": "queued", "progress": 3,
            "message": "Na fila…", "clips": [], "created_at": time.time(),
        }
        with JOBS_LOCK:
            JOBS[job["id"]] = job
            save_job(job)
        threading.Thread(target=process_job, args=(job,), daemon=True).start()
        self.send_json({"id": job["id"]}, 201)


if __name__ == "__main__":
    print(f"Corta Aí rodando em http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
