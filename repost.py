#!/usr/bin/env python3
"""Repost semanal Instagram -> TikTok (Central de Músicos).

Baixa os Reels da conta pela API oficial do Instagram e edita no formato TikTok
com ffmpeg. Os vídeos vão para uma release pública do GitHub e a lista do lote
fica em ultimo_lote.json; o Claude lê essa lista, sobe os vídeos no vidIQ e posta
no TikTok depois da aprovação do Abner, um por um.
"""
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap

import requests

ROOT = pathlib.Path(__file__).resolve().parent
STATE_FILE = ROOT / "state.json"
TOKEN_FILE = ROOT / "ig_token.enc"
IG = "https://graph.instagram.com"
FB = "https://graph.facebook.com"
IG_USERNAME = "centraldemusicos"


def is_fb(tok):
    """Token do Facebook (usuário do sistema do Business Manager) começa com EAA."""
    return tok.startswith("EAA")
BATCH = int(os.environ.get("BATCH_SIZE") or 3)
OUT = ROOT / "out"
MANIFEST = ROOT / "ultimo_lote.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "absfiorili-eng/central-tiktok-repost")

HASHTAGS = "#casamento #musicaaovivo #cerimoniadecasamento #casamentosp #bandaparacasamento"
REFORCO = "Tudo ao vivo"
CTA = "Quer música ao vivo\nno seu casamento?\nCentral de Músicos\nLink na bio"
GANCHO_PADRAO = "Música ao vivo que emociona"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿←-⇿⬀-⯿️‍]")


# ---------- Instagram ----------
def _openssl(extra, data):
    cmd = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-a", "-A", *extra, "-pass", "env:TOKEN_KEY"]
    return subprocess.run(cmd, input=data, capture_output=True, check=True).stdout


def _token_ok(tok):
    r = requests.get(f"{FB if is_fb(tok) else IG}/me", params={"access_token": tok}, timeout=30)
    return r.ok


def get_token():
    candidates = []
    if TOKEN_FILE.exists() and os.environ.get("TOKEN_KEY"):
        try:
            candidates.append(_openssl(["-d"], TOKEN_FILE.read_bytes()).decode().strip())
        except subprocess.CalledProcessError:
            pass
    if os.environ.get("IG_TOKEN"):
        candidates.append(os.environ["IG_TOKEN"].strip())
    for tok in candidates:
        if _token_ok(tok):
            return tok if is_fb(tok) else refresh(tok)  # token de usuário do sistema não vence
    sys.exit("Token do Instagram inválido ou vencido: gere um novo e atualize o secret IG_TOKEN.")


def refresh(tok):
    """Renova o token (vale 60 dias) e guarda a versão nova criptografada no repositório."""
    r = requests.get(f"{IG}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": tok}, timeout=30)
    new = r.json().get("access_token") if r.ok else None
    if not new:
        print("Aviso: token não renovado agora:", r.text[:200])
        return tok
    if os.environ.get("TOKEN_KEY"):
        TOKEN_FILE.write_bytes(_openssl([], new.encode()))
    return new


def _check(r, what):
    if not r.ok:
        sys.exit(f"Erro ao {what}: HTTP {r.status_code} {r.text[:500]}")


def list_videos(tok):
    """Vídeos da conta, do mais novo para o mais antigo."""
    fields = "id,caption,media_type,media_url,permalink,timestamp"
    if is_fb(tok):
        r = requests.get(f"{FB}/me/accounts", timeout=30, params={
            "fields": "instagram_business_account{id,username}", "limit": 100, "access_token": tok})
        _check(r, "listar as Páginas do token")
        accounts = [p["instagram_business_account"] for p in r.json().get("data", []) if p.get("instagram_business_account")]
        acc = next((a for a in accounts if a.get("username") == IG_USERNAME), accounts[0] if accounts else None)
        if not acc:
            sys.exit("O token não enxerga nenhuma conta do Instagram: atribua a Página/Instagram ao usuário do sistema.")
        url = f"{FB}/{acc['id']}/media"
        print(f"Conta do Instagram: @{acc.get('username')} ({acc['id']})")
    else:
        url = f"{IG}/me/media"
    params = {"fields": fields, "limit": 50, "access_token": tok}
    out = []
    while url:
        r = requests.get(url, params=params, timeout=60)
        if not r.ok and is_fb(tok):
            perms = requests.get(f"{FB}/me/permissions", params={"access_token": tok}, timeout=30).json()
            print("Permissões do token:", [x.get("permission") for x in perms.get("data", []) if x.get("status") == "granted"])
        _check(r, "listar os vídeos do Instagram")
        j = r.json()
        out += [m for m in j.get("data", []) if m.get("media_type") == "VIDEO"]
        url, params = j.get("paging", {}).get("next"), None
    return out


def shortcode(m):
    hit = re.search(r"/(?:reel|reels|p|tv)/([^/?#]+)", m.get("permalink", ""))
    return hit.group(1) if hit else m["id"]


# ---------- Textos ----------
def first_sentence(caption):
    c = re.sub(r"[#@]\S+", "", caption or "").strip()
    return re.split(r"(?<=[.!?])\s|\n", c)[0].strip() if c else ""


def make_hook(caption):
    s = re.sub(r"\s{2,}", " ", EMOJI.sub("", first_sentence(caption))).strip(" .!-–—")
    if len(s) > 60:
        s = s[:60].rsplit(" ", 1)[0] + "…"
    return s or GANCHO_PADRAO


def tiktok_caption(caption):
    s = first_sentence(caption) or "Música ao vivo que emociona 💙"
    if len(s) > 150:
        s = s[:150].rsplit(" ", 1)[0] + "…"
    return f"{s} Música ao vivo pela Central de Músicos. {HASHTAGS}"


# ---------- Edição ----------
def find_font():
    bundled = ROOT / "fonts" / "Montserrat-ExtraBold.ttf"
    if bundled.exists():
        return str(bundled)
    for pattern in ("Montserrat:style=ExtraBold", "Montserrat:bold", "DejaVu Sans:bold"):
        f = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True).stdout
        if f and (pattern.startswith("DejaVu") or "ontserrat" in f):
            return f
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _probe(path, entries, stream=None):
    cmd = ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(path)]
    if stream:
        cmd[3:3] = ["-select_streams", stream]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def _esc(p):
    return re.sub(r"([\\:'\[\],;])", r"\\\1", str(p))


def edit(src, dst, hook, workdir):
    dur = float(_probe(src, "format=duration"))
    ss, T = (dur - 25, 24.5) if dur > 30 else (0, max(1.0, dur - 0.3))
    files = {}
    for name, text in (("hook", textwrap.fill(hook, 22)), ("ref", REFORCO), ("cta", CTA)):
        files[name] = pathlib.Path(workdir) / f"{name}.txt"
        files[name].write_text(text, encoding="utf-8")
    font = _esc(find_font())

    def fade(a):
        return f"alpha='if(lt(t,{a}+0.3),(t-{a})/0.3,1)'"

    base = f"fontfile={font}:fontcolor=white:text_align=C:x=(w-text_w)/2"
    vf = ["scale=1080:1920:force_original_aspect_ratio=increase", "crop=1080:1920", "setsar=1", "fps=30",
          f"drawtext={base}:textfile={_esc(files['hook'])}:fontsize=64:borderw=6:bordercolor=black:"
          f"line_spacing=14:y=h*0.10:enable='between(t,0,4)':{fade(0)}"]
    if T > 13:
        vf.append(f"drawtext={base}:textfile={_esc(files['ref'])}:fontsize=56:borderw=5:bordercolor=black:"
                  f"y=h*0.12:enable='between(t,8,12)':{fade(8)}")
    if T >= 10:
        a = round(T - 5, 2)
        vf.append(f"drawtext={base}:textfile={_esc(files['cta'])}:fontsize=54:line_spacing=12:box=1:"
                  f"boxcolor=0x0A285A@0.78:boxborderw=30:y=h*0.10:enable='between(t,{a},{T})':{fade(a)}")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ss:.2f}", "-i", str(src), "-t", f"{T:.2f}",
           "-vf", ",".join(vf), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]
    if _probe(src, "stream=index", "a"):
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    else:
        cmd += ["-an"]
    subprocess.run(cmd + ["-movflags", "+faststart", str(dst)], check=True)
    return ss, T


# ---------- Principal ----------
def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {"done": {}}
    state.setdefault("done", {})
    now = datetime.datetime.now(datetime.timezone.utc)
    tag = "lote-" + now.strftime("%Y%m%d-%H%M")
    tok = get_token()
    pending = [v for v in list_videos(tok) if shortcode(v) not in state["done"]]
    OUT.mkdir(exist_ok=True)
    lote = {"tag": tag, "criado_em": now.isoformat(timespec="seconds"), "videos": [], "falhas": []}
    for v in pending[:BATCH]:
        sc = shortcode(v)
        try:
            if not v.get("media_url"):
                raise RuntimeError("o Instagram não liberou o arquivo deste vídeo")
            with tempfile.TemporaryDirectory() as d:
                src = pathlib.Path(d) / "src.mp4"
                with requests.get(v["media_url"], stream=True, timeout=300) as r:
                    r.raise_for_status()
                    with open(src, "wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                hook = make_hook(v.get("caption"))
                name = f"{sc}.mp4"
                ss, T = edit(src, OUT / name, hook, d)
            lote["videos"].append({
                "shortcode": sc, "ig_link": v.get("permalink"), "ig_date": v.get("timestamp", "")[:10],
                "gancho": hook, "legenda": tiktok_caption(v.get("caption")),
                "trecho": f"{ss:.1f}s +{T:.1f}s", "duracao": T,
                "url": f"https://github.com/{REPO}/releases/download/{tag}/{name}"})
            state["done"][sc] = {"ig_date": v.get("timestamp", "")[:10], "lote": tag, "gancho": hook}
        except Exception as e:  # um vídeo com problema não trava o lote
            print(f"Falha em {sc}: {e}", file=sys.stderr)
            lote["falhas"].append({"shortcode": sc, "ig_link": v.get("permalink"), "erro": str(e)})
    lote["restantes"] = max(0, len(pending) - len(lote["videos"]) - len(lote["falhas"]))
    save(MANIFEST, lote)
    save(STATE_FILE, state)
    print(f"{len(lote['videos'])} vídeo(s) prontos; restam {lote['restantes']}.")


if __name__ == "__main__":
    main()
