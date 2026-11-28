"""Montagem do tutorial: tela da marca + captura da app + cartões + capítulos + legendas + voz.

Uso: python tools\\tutorial\\montar.py <pasta_trabalho> <saida.mp4> [--rapido]
     (<pasta> tem captura.mp4, linha_tempo.json e voz\\*.wav, feitos por tts.ps1 e realizar.py)
--rapido: pré-visualização em h264_qsv (minutos); sem a opção, master libx264 slow CRF 18.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ptz_studio import __version__  # noqa: E402
from ptz_studio.media import find_ffmpeg  # noqa: E402

WORK = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
FAST = "--rapido" in sys.argv
FF = find_ffmpeg()
FFPROBE = str(Path(FF).with_name("ffprobe.exe"))
FONTS = Path(r"E:\ALFLOR-DIGITAL\divulgacao\kit2027\fonts")
ROTEIRO = json.loads(Path(__file__).with_name("roteiro.json").read_text(encoding="utf-8"))
W, H, FPS = 1920, 1080, 30
VX, VY, VW, VH = 160, 26, 1600, 900          # a app dentro da tela
INTRO, XF1, OUTRO, XF2 = 4.0, 0.6, 5.0, 0.8
BAND_Y = VY + VH                               # faixa das legendas
FOOTER_H = 44
NAVY, NAVY2, GOLD, GOLD2, CREAM = (21, 52, 79), (9, 20, 32), (200, 147, 31), (242, 196, 106), (244, 238, 226)
MAIN_OFF = INTRO - XF1                         # a captura começa aqui na linha de tempo final
A = WORK / "montagem"
A.mkdir(exist_ok=True)


def font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    for f in (FONTS / "Montserrat.ttf", Path(r"C:\Windows\Fonts\segoeuib.ttf")):
        if f.exists():
            ft = ImageFont.truetype(str(f), size)
            try:
                ft.set_variation_by_name(weight)
            except Exception:
                pass
            return ft
    return ImageFont.load_default()


def probe_dur(p: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def gradient(w: int, h: int) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.clip(np.sqrt(((xx - w * 0.7) / w) ** 2 + ((yy - h * 0.25) / h) ** 2) * 1.4, 0, 1)[..., None]
    img = np.array(NAVY, np.float32) * (1 - r) + np.array(NAVY2, np.float32) * r
    return Image.fromarray(img.astype(np.uint8), "RGB")


def footer(img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    y0 = H - FOOTER_H
    for i in range(FOOTER_H):   # faixa escura em gradiente + filete dourado (padrão Alflor)
        k = i / FOOTER_H
        d.line([(0, y0 + i), (W, y0 + i)], fill=tuple(int(8 + 10 * k) for _ in range(3)))
    d.line([(0, y0), (W, y0)], fill=GOLD, width=2)
    f1, f2 = font(20, "Bold"), font(20, "Regular")
    t1, t2 = "Alflor Digital", "  Gráfica · 930 619 751"
    w1 = d.textlength(t1, font=f1)
    x = (W - w1 - d.textlength(t2, font=f2)) / 2
    d.text((x, y0 + 11), t1, font=f1, fill=GOLD2)
    d.text((x + w1, y0 + 11), t2, font=f2, fill=CREAM)


def make_canvas() -> Path:
    img = gradient(W, H)
    d = ImageDraw.Draw(img)
    # moldura subtil à volta da app
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle([VX - 6, VY - 2, VX + VW + 6, VY + VH + 10], fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img.convert("RGBA"), sh.filter(ImageFilter.GaussianBlur(14))).convert("RGB")
    d = ImageDraw.Draw(img)
    d.rectangle([VX - 1, VY - 1, VX + VW, VY + VH], outline=(60, 80, 100))
    footer(img)
    p = A / "tela.png"
    img.save(p)
    return p


def make_card(kind: str) -> Path:
    img = gradient(W, H)
    d = ImageDraw.Draw(img)
    try:
        logo = Image.open(ROOT / "build" / "alflor_studio.ico").convert("RGBA").resize((150, 150), Image.LANCZOS)
        img.paste(logo, (W // 2 - 75, 230), logo)
    except Exception:
        pass
    ft, fs, fsm = font(104, "ExtraBold"), font(38, "Medium"), font(28, "Regular")
    title = "Alflor Studio"
    d.text(((W - d.textlength(title, font=ft)) / 2, 400), title, font=ft, fill=CREAM)
    d.line([(W / 2 - 160, 545), (W / 2 + 160, 545)], fill=GOLD, width=4)
    if kind == "intro":
        lines = [("Tutorial passo a passo", fs, GOLD2), (f"versão {__version__} · PTZ · chroma · tracking com IA · foto RAW · vídeo Log", fsm, CREAM)]
    else:
        lines = [("Instalar: AlflorStudio-" + __version__ + "-Setup.exe", fs, GOLD2),
                 ("github.com/Alflor2022/alflor-studio", fsm, CREAM),
                 ("sem administrador · Windows 10/11", fsm, (170, 185, 200))]
    y = 580
    for txt, f, col in lines:
        d.text(((W - d.textlength(txt, font=f)) / 2, y), txt, font=f, fill=col)
        y += f.size + 26
    footer(img)
    p = A / f"cartao_{kind}.png"
    img.save(p)
    return p


def ass_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def chunks(text: str, maxlen: int = 84) -> list[str]:
    """Frases → blocos de até 2 linhas × 42 caracteres (regra de legendagem 16:9)."""
    sentences = re.split(r"(?<=[.:;!?])\s+", text.strip())
    out = []
    for s in sentences:
        while len(s) > maxlen:
            cut = s.rfind(",", 0, maxlen)
            cut = cut + 1 if cut > 30 else s.rfind(" ", 0, maxlen)
            out.append(s[:cut].strip())
            s = s[cut:].strip()
        if s:
            out.append(s)
    return out


def make_ass(timeline: dict, voice_at: dict) -> Path:
    fontname = "Montserrat"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Legenda,{fontname},34,&H00F4EEE2,&H000000FF,&H00140C06,&H96000000,-1,0,0,0,100,100,0,0,1,2.2,1,2,160,160,52,1
Style: Capitulo,{fontname},46,&H00F4EEE2,&H000000FF,&H00140C06,&HC8140C06,-1,0,0,0,100,100,0.5,0,3,14,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    texts = {c["id"]: c for c in ROTEIRO["cenas"]}
    for sid, (t0, dur) in voice_at.items():
        parts = chunks(texts[sid]["texto"])
        total = sum(len(p) for p in parts)
        t = t0
        for ptxt in parts:
            d = dur * len(ptxt) / total
            wrapped = r"\N".join(textwrap.wrap(ptxt, 44))
            ev.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d - 0.04)},Legenda,,0,0,0,,{wrapped}")
            t += d
    for sc in timeline["cenas"]:
        cap = texts.get(sc["id"], {}).get("capitulo")
        if cap:
            t0 = MAIN_OFF + sc["start"]
            num, _, name = cap.partition(" · ")
            txt = (r"{\fad(250,350)\pos(" + str(VX + 40) + "," + str(VY + 118) + r")}{\c&H1FC8F2&}" + num +
                   r"  {\c&HE2EEF4&}" + name)
            ev.append(f"Dialogue: 1,{ass_time(t0 + 0.2)},{ass_time(t0 + 3.6)},Capitulo,,0,0,0,,{txt}")
    p = A / "legendas.ass"
    p.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return p


def make_music(total: float) -> Path:
    """Música original gerada por código: pad ambiente (Cmaj9 → Am9 → Fmaj9 → G6/9), 64 BPM,
    entrada suave e acorde final que fica a soar no cartão de fecho («button»). Sem direitos de terceiros."""
    sr = 48000
    n = int(total * sr)
    t_ = np.arange(n) / sr
    midi = lambda m: 440.0 * 2 ** ((m - 69) / 12)
    prog = [[48, 55, 59, 62, 64], [45, 52, 55, 59, 60], [41, 48, 52, 55, 57], [43, 50, 55, 57, 59]]
    bar = 60 / 64 * 4                                   # 4 tempos a 64 BPM ≈ 3,75 s por acorde
    out = np.zeros((n, 2), np.float32)
    rng = np.random.default_rng(7)
    k = 0
    start = 0.0
    while start < total:
        notes = prog[k % len(prog)] if start + bar < total - 6 else [48, 55, 59, 64, 67]   # final em Dó
        length = bar * 1.6 if start + bar < total - 6 else total - start
        i0, i1 = int(start * sr), min(n, int((start + length) * sr))
        tt = t_[i0:i1] - start
        env = np.minimum(1, tt / 1.2) * np.minimum(1, np.maximum(0, (length - tt) / 1.8))
        for j, m in enumerate(notes):
            f = midi(m + 12 if j >= 2 else m)
            for det, pan in ((-0.0025, 0.3), (0.0025, 0.7)):   # dois osciladores desafinados = coro
                ph = rng.uniform(0, 6.28)
                s = (np.sin(2 * np.pi * f * (1 + det) * tt + ph) + 0.25 * np.sin(4 * np.pi * f * (1 + det) * tt + ph)) * env
                amp = 0.06 if j < 2 else 0.045
                out[i0:i1, 0] += (s * amp * (1 - pan)).astype(np.float32)
                out[i0:i1, 1] += (s * amp * pan).astype(np.float32)
        start += bar
        k += 1
    # «reverb» simples: ecos difusos decrescentes
    wet = np.zeros_like(out)
    for d_ms, g in ((83, 0.35), (127, 0.3), (191, 0.24), (263, 0.18), (347, 0.13), (461, 0.09)):
        d = int(d_ms * sr / 1000)
        wet[d:] += out[:-d] * g
        wet[d:, ::-1] += out[:-d] * g * 0.5
    mix = out + 0.6 * wet
    fade_in = np.minimum(1, t_ / 2.5)[:, None]
    mix *= fade_in
    mix /= max(1e-6, float(np.abs(mix).max()))
    mix *= 10 ** (-12 / 20)                             # pico −12 dBFS antes do ducking
    pth = A / "musica.wav"
    import wave
    with wave.open(str(pth), "wb") as wv:
        wv.setnchannels(2)
        wv.setsampwidth(2)
        wv.setframerate(sr)
        wv.writeframes((mix * 32767).astype(np.int16).tobytes())
    return pth


def run(cmd: list[str], label: str) -> None:
    print(f"== {label}", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=0x00004000)   # prioridade abaixo do normal
    if r.returncode != 0:
        errs = [ln for ln in r.stderr.splitlines()
                if any(k in ln for k in ("rror", "nvalid", "failed", "annot", "No such", "Unable"))]
        print("\n".join(errs[-40:]) or r.stderr[-3000:])
        raise SystemExit(f"falhou: {label}")


def main() -> None:
    timeline = json.loads((WORK / "linha_tempo.json").read_text(encoding="utf-8"))
    cap = WORK / "captura.mp4"
    dc = probe_dur(cap)
    total = MAIN_OFF + dc - XF2 + OUTRO
    print(f"captura {dc:.1f}s → vídeo final {total:.1f}s", flush=True)

    # --- voz: posição de cada fala na linha de tempo final
    voice_at = {}
    for sc in timeline["cenas"]:
        sid = sc["id"]
        if sid == "_fim":
            continue
        wav = WORK / "voz" / f"{sid}.wav"
        dur = probe_dur(wav)
        voice_at[sid] = (0.9 if sid == "00_intro" else MAIN_OFF + sc["start"] + 0.25, dur)
    ids = list(voice_at)
    for a, b in zip(ids, ids[1:]):           # nunca sobrepor falas
        if voice_at[a][0] + voice_at[a][1] > voice_at[b][0]:
            print(f"AVISO: {a} sobrepõe {b}", flush=True)
    chain = ("aresample=48000,highpass=f=80,equalizer=f=200:t=q:w=1:g=-2,equalizer=f=3000:t=q:w=1:g=2,"
             "deesser=i=0.4:m=0.5:f=0.5,acompressor=threshold=-18dB:ratio=3:attack=5:release=120:makeup=2")
    cmd = [FF, "-y", "-hide_banner"]
    fc = []
    for i, sid in enumerate(ids):
        cmd += ["-i", str(WORK / "voz" / f"{sid}.wav")]
        ms = int(voice_at[sid][0] * 1000)
        fc.append(f"[{i}:a]{chain},adelay={ms}|{ms}[v{i}]")
    fc.append("".join(f"[v{i}]" for i in range(len(ids))) + f"amix=inputs={len(ids)}:normalize=0,apad,atrim=0:{total:.3f},"
              "aformat=channel_layouts=stereo,asplit=2[vo][sc]")
    music = make_music(total)
    cmd += ["-i", str(music)]
    m = len(ids)
    # música −8 dB e ducking sob a voz (≈ −18 a −24 dB abaixo da fala)
    fc.append(f"[{m}:a]volume=-8dB,aformat=channel_layouts=stereo[mu];"
              "[mu][sc]sidechaincompress=threshold=0.015:ratio=12:attack=25:release=450:makeup=1[mduck];"
              "[vo][mduck]amix=inputs=2:normalize=0[aout]")
    voz = A / "voz_montada.wav"
    run(cmd + ["-filter_complex", ";".join(fc), "-map", "[aout]", "-c:a", "pcm_s16le", str(voz)], "voz + música (ducking)")

    # --- imagem
    canvas, intro, outro = make_canvas(), make_card("intro"), make_card("outro")
    ass = make_ass(timeline, voice_at)
    off2 = MAIN_OFF + dc - XF2
    starts = {sc["id"]: sc["start"] for sc in timeline["cenas"]}
    s1 = starts.get("01_interface", 0.0)
    # (cena, segundos depois do início) dos melhores momentos
    picks = [("05_chroma", 15.5), ("11_mesa", 13.0), ("03_imagem", 7.8), ("08_guias", 7.5), ("06_tracking", 6.0), ("05_chroma", 11.0)]
    clips = [(starts[c] + o) for c, o in picks if c in starts]
    teaser = ""
    cap_in = ["-i", str(cap)]
    clip_in: list[str] = []
    if s1 > 4 and clips:
        # cada plano é uma entrada própria com procura direta (-ss): um split+trim guardava em RAM
        # todos os frames 1080p entre os cortes e esgotava a memória («Cannot allocate memory»)
        L = s1 / len(clips)
        cap_in = ["-ss", f"{s1:.3f}", "-i", str(cap)]
        for a in clips:
            clip_in += ["-ss", f"{a:.3f}", "-t", f"{L:.3f}", "-i", str(cap)]
        teaser = ("".join(f"[{5 + i}:v]setpts=PTS-STARTPTS[c{i}];" for i in range(len(clips))) +
                  "[2:v]setpts=PTS-STARTPTS[r];" +
                  "".join(f"[c{i}]" for i in range(len(clips))) + f"[r]concat=n={len(clips) + 1}:v=1:a=0[capv];")
        print(f"gancho: {len(clips)} planos de {L:.1f}s no lugar de {s1:.1f}s parados", flush=True)
    src_app = "[capv]" if teaser else "[2:v]"
    fontsdir = str(FONTS).replace("\\", "/").replace(":", r"\:")
    ass_f = str(ass).replace("\\", "/").replace(":", r"\:")
    vf = (teaser + f"[0:v]fps={FPS},format=yuv420p,setsar=1[intro];"
          f"[1:v]fps={FPS},format=yuv420p,setsar=1[bg];"
          f"{src_app}fps={FPS},scale={VW}:{VH}:flags=lanczos,setsar=1[app];"
          f"[bg][app]overlay={VX}:{VY}:shortest=1,format=yuv420p[main];"
          f"[3:v]fps={FPS},format=yuv420p,setsar=1[outro];"
          f"[intro][main]xfade=transition=fade:duration={XF1}:offset={INTRO - XF1}[im];"
          f"[im][outro]xfade=transition=fade:duration={XF2}:offset={off2:.3f}[all];"
          f"[all]subtitles=filename='{ass_f}':fontsdir='{fontsdir}',format=yuv420p[v]")
    enc = (["-c:v", "h264_qsv", "-global_quality", "20", "-preset", "medium"] if FAST else
           ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-threads", "4"])
    cmd = [FF, "-y", "-hide_banner", "-filter_threads", "2",
           "-loop", "1", "-framerate", str(FPS), "-t", str(INTRO), "-i", str(intro),
           "-loop", "1", "-framerate", str(FPS), "-t", f"{dc:.3f}", "-i", str(canvas),
           *cap_in,
           "-loop", "1", "-framerate", str(FPS), "-t", str(OUTRO), "-i", str(outro),
           "-i", str(voz),
           *clip_in,
           "-filter_complex", vf, "-map", "[v]", "-map", "4:a",
           *enc, "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "pcm_s16le", "-t", f"{total:.3f}", str(A / "sem_loudness.mkv")]
    run(cmd, "imagem: tela + app + cartões + capítulos + legendas")

    # --- loudness em 2 passagens (−14 LUFS / −1 dBTP) e entrega
    lsc = Path(r"C:\Users\alflo\.claude\skills\pos-producao-hollywood\scripts\loudnorm2.py")
    import os
    env = dict(os.environ, PATH=str(Path(FF).parent) + os.pathsep + os.environ.get("PATH", ""))
    print("== loudness (2 passagens)", flush=True)
    r = subprocess.run([sys.executable, str(lsc), str(A / "sem_loudness.mkv"), str(OUT)], capture_output=True, text=True, env=env)
    print(r.stdout.strip(), r.stderr.strip()[-1500:])
    print(f"pronto: {OUT}")


if __name__ == "__main__":
    main()
