# Orbis (09.12.2026): локальный синтез речи — без интернета и платы за запрос. Три движка:
#   Piper (piper-tts):  voice: ru_RU-dmitri-medium   (файлы .onnx + .onnx.json в voices_dir)
#   Silero (torch):     voice: silero:xenia          (aidar, baya, kseniya, eugene, xenia; модель silero_v5_6_ru.pt)
#   Vosk (vosk-tts):    voice: vosk:0 … vosk:4       (модель vosk-model-tts-ru-0.9-multi — в кеше vosk, ~/.cache/vosk)
# Фраза оракула короткая — озвучивается целиком (режется только по переводу строки).
# ffmpeg_af — необязательный фильтр звука ffmpeg (-af) поверх голоса.
# «Покажи голоса» — все голоса по очереди (demo_sentences, вызывает core/connection.py).
import os
import subprocess
import threading
import uuid
import wave
from datetime import datetime

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase

TAG = __name__
logger = setup_logging()

_lock = threading.Lock()
_cache = {}         # загруженные модели (загрузка — секунды, держим в памяти)
VOICES_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "orbis-server", "voices")
SILERO_FILE = "silero_v5_6_ru.pt"
VOSK_MODEL = "vosk-model-tts-ru-0.9-multi"

# ---------- показ голосов ----------
_demo = {}
DEMO_PHRASE = "Ветер перемен уже шепчет твоё имя"
# подземелье: каменный зал — несколько коротких отражений; тон ниже с сохранением тембра (rubberband)
def _deep(pitch, hall="40|75|115|170:0.35|0.28|0.22|0.16", bass=4, giant=False):
    p = (f"asetrate=22050*{pitch},aresample=22050,atempo={1 / pitch:.4f}" if giant
         else f"rubberband=pitch={pitch}:formant=preserved")
    return f"{p},equalizer=f=110:t=q:w=1:g={bass},aecho=0.8:0.85:{hall},"


# показ голосов: (название, голос, эффект перед выравниванием громкости)
DEMO_VOICES = [
    ("Вариант один, ниже", "vosk:4", _deep(0.9, hall="30|60:0.25|0.15", bass=3)),
    ("Вариант два, подземелье", "vosk:4", _deep(0.85)),
    ("Вариант три, глубже", "vosk:4", _deep(0.8, bass=5)),
    ("Вариант четыре, бездонно", "vosk:4", _deep(0.75, hall="50|95|150|220|300:0.38|0.3|0.24|0.18|0.12", bass=6)),
    ("Вариант пять, великан", "vosk:4", _deep(0.85, giant=True)),
]
_LOUD = "acompressor=threshold=-24dB:ratio=4:attack=5:release=120:makeup=6dB,alimiter=limit=0.95"

# Голос оракула на выбор (Костя 11.12.2026: перебирать шторкой кноба). Шар шлёт номер в заголовке Orbis-Voice при каждом
# подключении; тот же порядок — в прошивке (cc.c, make_voice.py). Громкость — как у «великана» в .config.yaml
_LOUD_ORBIS = "acompressor=threshold=-24dB:ratio=4:attack=5:release=120:makeup=6dB,volume=12dB,alimiter=limit=0.97"
ORBIS_VARIANTS = [
    ("обычный", "vosk:4", ""),
    ("ниже", "vosk:4", _deep(0.9, hall="30|60:0.25|0.15", bass=3)),
    ("подземелье", "vosk:4", _deep(0.85)),
    ("глубже", "vosk:4", _deep(0.8, bass=5)),
    ("бездонно", "vosk:4", _deep(0.75, hall="50|95|150|220|300:0.38|0.3|0.24|0.18|0.12", bass=6)),
    ("великан", "vosk:4", _deep(0.85, giant=True)),
]


def orbis_variant_af(i):
    """Голос и фильтр варианта i (None — нет такого)."""
    if not 0 <= i < len(ORBIS_VARIANTS):
        return None
    name, voice, af = ORBIS_VARIANTS[i]
    return name, voice, af + _LOUD_ORBIS


def _key(text):
    return "".join(ch for ch in text.lower() if ch.isalnum())


def demo_sentences():
    """Фразы показа голосов по порядку; голос каждой — в _demo."""
    out = []
    _demo.clear()
    for label, voice, af in DEMO_VOICES:
        t = f"{label}. {DEMO_PHRASE}."
        _demo[_key(t)] = (voice, af + _LOUD)
        out.append(t)
    return out


# ---------- движки ----------
def _piper(voice, text, path, length_scale):
    from piper_tts import PiperVoice, SynthesisConfig
    k = "piper:" + voice
    if k not in _cache:
        _cache[k] = PiperVoice.load(os.path.join(VOICES_DIR, voice + ".onnx"))
    with wave.open(path, "wb") as w:
        _cache[k].synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=length_scale))


def _silero(speaker, text, path, length_scale):
    import torch
    if "silero" not in _cache:
        torch.set_num_threads(4)
        imp = torch.package.PackageImporter(os.path.join(VOICES_DIR, SILERO_FILE))
        _cache["silero"] = imp.load_pickle("tts_models", "model")
    audio = _cache["silero"].apply_tts(text=text, speaker=speaker, sample_rate=48000, put_accent=True, put_yo=True)
    pcm = (audio.clamp(-1, 1) * 32767).short().numpy().tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(pcm)


def _vosk(speaker, text, path, length_scale):
    from vosk_tts import Model, Synth
    if "vosk" not in _cache:
        _cache["vosk"] = Synth(Model(model_name=VOSK_MODEL))      # модель — в кеше vosk (~/.cache/vosk), качается сама
    _cache["vosk"].synth(text, path, speaker_id=int(speaker), speech_rate=1.0 / length_scale)


def synth(voice, text, path, length_scale=1.0):
    with _lock:         # модели не рассчитаны на одновременные вызовы
        if voice.startswith("silero:"):
            _silero(voice[7:], text, path, length_scale)
        elif voice.startswith("vosk:"):
            _vosk(voice[5:], text, path, length_scale)
        else:
            _piper(voice, text, path, length_scale)


def _preload():
    """Silero и Vosk грузятся по 10+ с — заранее, в фоне (лимит сервера — 15 с на фразу)."""
    for v in ("silero:xenia", "vosk:0"):
        try:
            synth(v, "Тест.", os.path.join(os.environ.get("TEMP", "."), f"orbis_preload_{uuid.uuid4().hex}.wav"))
        except Exception as e:
            logger.bind(tag=TAG).warning(f"предзагрузка {v}: {e}")
    logger.bind(tag=TAG).info("голоса Silero и Vosk загружены")


threading.Thread(target=_preload, daemon=True).start()


class TTSProvider(TTSProviderBase):
    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.audio_file_type = "wav"
        self.voice = config.get("voice", "ru_RU-denis-medium")
        self.length_scale = float(config.get("length_scale", 1.0))     # > 1 — медленнее
        self.ffmpeg_af = (config.get("ffmpeg_af") or "").strip()
        # резать только по переводу строки: ответ оракула (одна строка) — целиком, показ голосов — по фразе
        self.first_sentence_punctuations = ("\n",)
        self.punctuations = ("\n",)

    def set_orbis_variant(self, i):
        v = orbis_variant_af(i)
        if v:
            name, self.voice, self.ffmpeg_af = v
            logger.bind(tag=TAG).info(f"Orbis: голос «{name}» ({self.voice})")

    def generate_filename(self, extension=".wav"):
        return os.path.join(self.output_file, f"tts-{datetime.now().date()}@{uuid.uuid4().hex}{extension}")

    async def text_to_speak(self, text, output_file):
        try:
            voice, af = self.voice, self.ffmpeg_af
            d = _demo.get(_key(text))
            if d:                                   # показ голосов: свой голос у каждой фразы
                voice, af = d
            tmp = output_file or self.generate_filename()
            os.makedirs(os.path.dirname(tmp) or ".", exist_ok=True)
            raw = tmp + ".raw.wav" if af else tmp
            synth(voice, text, raw, self.length_scale)
            if af:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", af, tmp], check=True)
                os.remove(raw)
            if output_file:
                return None
            with open(tmp, "rb") as f:
                data = f.read()
            os.remove(tmp)
            return data
        except Exception as e:
            raise Exception(f"TTS ({self.voice}): {e}")
