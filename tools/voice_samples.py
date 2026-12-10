"""Orbis: образцы голосов Piper — все голоса как есть и с эффектами («мистика»), чтобы послушать и выбрать.

%LOCALAPPDATA%\\orbis-server\\venv\\Scripts\\python.exe tools\\voice_samples.py <папка для wav> [фраза]
Голоса — %LOCALAPPDATA%\\orbis-server\\voices, ffmpeg — %LOCALAPPDATA%\\orbis-server\\bin.
Эффект — строка фильтра ffmpeg (-af); то же самое пишется в ffmpeg_af в настройках сервера.
"""
import glob, os, subprocess, sys, wave
from piper_tts import PiperVoice, SynthesisConfig

BASE = os.path.join(os.environ["LOCALAPPDATA"], "orbis-server")
FFMPEG = os.path.join(BASE, "bin", "ffmpeg.exe")
SR = 22050

# тон ниже в k раз при той же скорости: asetrate + aresample + atempo
def low(k):
    return f"asetrate={SR}*{k},aresample={SR},atempo={1 / k:.4f}"

EFFECTS = {
    "глубокий": low(0.8) + ",aecho=0.8:0.7:60:0.3",
    "пещера": low(0.85) + ",aecho=0.8:0.88:120|240:0.4|0.25",
    "трансформер": low(0.82) + ",afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75,aecho=0.8:0.6:40:0.3",
    "шёпот": "afftfilt=real='hypot(re,im)*cos((random(0)*2-1)*2*3.14)':imag='hypot(re,im)*sin((random(1)*2-1)*2*3.14)':win_size=128:overlap=0.8,aecho=0.8:0.8:90:0.35",
    "бездна": low(0.7) + ",aecho=0.8:0.9:200|400|600:0.35|0.25|0.15,lowpass=f=3500",
}
FREE = ("denis", "dmitri")          # CC0 — годятся для изделия; irina — лицензия неизвестна, ruslan — CC BY-NC-SA


def main():
    out = sys.argv[1]
    text = sys.argv[2] if len(sys.argv) > 2 else "Ветер перемен уже шепчет твоё имя. Но дорога — всё та же."
    os.makedirs(out, exist_ok=True)
    syn = SynthesisConfig(length_scale=1.1)         # чуть медленнее — оракул не торопится
    for model in sorted(glob.glob(os.path.join(BASE, "voices", "*.onnx"))):
        name = os.path.basename(model).split("-")[1]
        voice = PiperVoice.load(model)
        plain = os.path.join(out, f"{name}.wav")
        with wave.open(plain, "wb") as w:
            voice.synthesize_wav(text, w, syn_config=syn)
        print(plain)
        if name not in FREE:
            continue
        for ename, af in EFFECTS.items():
            dst = os.path.join(out, f"{name}_{ename}.wav")
            subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", plain, "-af", af, dst], check=True)
            print(dst)


if __name__ == "__main__":
    main()
