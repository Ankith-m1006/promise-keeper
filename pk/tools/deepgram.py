"""Deepgram: a recording to text, and text to a spoken file. https://developers.deepgram.com/reference

Speaking is kind "write". The MP3 stays on this Sprite, but the text leaves it (Deepgram reads it) and every call spends the
owner's credit, so it should not run on its own. Transcribing changes nothing anywhere, so it is a read.
"""
import datetime as dt
import os
import re
import uuid

from . import tool
from .. import ledger
from ._util import call, cut, fail, tidy, web_url


@tool("deepgram", "read", "Turn a recording at a public web address into text, for example a voice note or a call.",
      {"url": "Public address of the audio file", "language": "Language code like en or hi; detected if left out"}, ["language"])
def deepgram_transcribe(url, language=""):
    lang, q = language.strip(), {"model": "nova-3-general", "smart_format": "true"}
    if lang and not re.fullmatch(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{2,8})*", lang):
        raise ValueError("language must be a code like en or hi")
    q.update({"language": lang} if lang else {"detect_language": "true"})
    r = call("deepgram", "POST", "/v1/listen", {"url": web_url(url)}, query=q)
    channel = ((r.get("results") or {}).get("channels") or [{}])[0]
    best = (channel.get("alternatives") or [{}])[0]
    return tidy(text=cut(best.get("transcript")) or "[no speech found]", language=channel.get("detected_language") or lang,
                seconds=round((r.get("metadata") or {}).get("duration") or 0), confidence=best.get("confidence"))


@tool("deepgram", "write", "Turn English text into a spoken MP3 file saved on this Sprite.",
      {"text": "What to say, 2,000 characters at most"},
      preview=lambda a: "Make an MP3 of this text in an English voice. The text goes to Deepgram and uses your credit; "
      f"the file stays on this Sprite and is sent to nobody.\n\n{a['text']}")
def deepgram_speak(text):
    if len(text) > 2000:
        raise ValueError(f"Deepgram allows 2,000 characters, this is {len(text)}")
    audio = call("deepgram", "POST", "/v1/speak", {"text": text}, raw=True, query={"model": "aura-2-thalia-en", "encoding": "mp3"})
    if not audio or not isinstance(audio, (bytes, bytearray)):
        raise fail("deepgram", "it sent no audio")
    folder = os.path.join(ledger.HOME, "audio")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, f"{dt.datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.mp3")
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(audio)
    return {"saved": True, "file": path, "bytes": len(audio)}
