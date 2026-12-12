import hashlib
import subprocess
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg
import requests
import streamlit as st
from elevenlabs.client import ElevenLabs

PAIRS = ("English:en Urdu:ur Punjabi:pa Sindhi:sd Hindi:hi Arabic:ar Persian:fa "
         "Russian:ru Chinese:zh Japanese:ja Korean:ko Turkish:tr Spanish:es French:fr "
         "German:de Italian:it Portuguese:pt Dutch:nl Polish:pl Ukrainian:uk "
         "Indonesian:id Malay:ms Thai:th Vietnamese:vi Tamil:ta Telugu:te "
         "Marathi:mr Gujarati:gu Nepali:ne Swahili:sw Greek:el Hebrew:he "
         "Swedish:sv Norwegian:no Danish:da Finnish:fi Romanian:ro Czech:cs "
         "Hungarian:hu Uzbek:uz Kazakh:kk")
LANGUAGES = dict(pair.split(":") for pair in PAIRS.split())
VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm"}


def wait(get_item, done, label, box):
    """Status dekhta hai. Internet thori der band ho to dobara koshish karta hai."""
    start, errors = time.time(), 0
    while True:
        try:
            item = get_item()
            errors = 0
        except Exception:
            errors += 1
            if errors > 20:
                raise
            time.sleep(15)
            continue
        if item.status == done:
            return item
        if item.status == "failed":
            raise RuntimeError(f"{label}: fail ho gaya")
        minutes, seconds = divmod(int(time.time() - start), 60)
        box.info(f"{label}... {minutes} min {seconds} sec")
        time.sleep(10)


def dub(api_key, path, source, target, key, box):
    client = ElevenLabs(api_key=api_key)
    projects = st.session_state.setdefault("projects", {})
    jobs = st.session_state.setdefault("jobs", {})
    if key not in projects:  # same file dobara upload nahi hoti
        box.info("File upload ho rahi hai...")
        with open(path, "rb") as f:
            projects[key] = client.dubbing.project.create(
                file=f, source_language=source, reference=path.name).project_id
    pid = projects[key]
    try:
        wait(lambda: client.dubbing.project.get(pid), "ready", "File tayyar ho rahi hai", box)
    except RuntimeError:
        del projects[key]
        raise
    if (pid, target) not in jobs:
        jobs[pid, target] = client.dubbing.project.language.create(
            pid, target_language=target).language_id
    job = jobs[pid, target]
    try:
        result = wait(lambda: client.dubbing.project.language.get(pid, job),
                      "completed", "Translation ho rahi hai", box)
    except RuntimeError:
        del jobs[pid, target]
        raise

    audio = path.with_name("dubbed.wav")
    with requests.get(result.outputs.lossless_audio, stream=True, timeout=600) as response:
        response.raise_for_status()
        with open(audio, "wb") as f:
            for chunk in response.iter_content(1024 * 1024):
                f.write(chunk)
    return audio


def add_audio_to_video(video, audio):
    """Video ki quality wahi rakh kar nayi awaz lagata hai."""
    output = video.with_name("translated.mp4")
    codec = "libx264" if video.suffix == ".webm" else "copy"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y",
        "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", codec, "-c:a", "aac", "-b:a", "192k", str(output),
    ], check=True, capture_output=True)
    return output


st.set_page_config(page_title="AwazBridge", page_icon="🎙️")
st.markdown("""<style>
.hero {background: linear-gradient(120deg,#0f766e,#1e3a8a); color:white;
       padding:1.6rem; border-radius:18px; margin-bottom:1.2rem;}
.hero h1 {color:white; margin:0; padding:0;}
.hero p {margin:.4rem 0 0;}
.stButton button, .stDownloadButton button {width:100%; border-radius:12px; padding:.7rem;}
</style>
<div class="hero"><h1>🎙️ AwazBridge</h1>
<p>Aap ki awaz, har zaban mein</p></div>""", unsafe_allow_html=True)

api_key = st.text_input("ElevenLabs API key", type="password")
file = st.file_uploader("Video ya audio upload karein",
                        type=["mp4", "mov", "mkv", "webm", "mp3", "wav", "m4a"])
left, right = st.columns(2)
source = left.selectbox("Asal zaban", list(LANGUAGES), index=1)
target = right.selectbox("Nayi zaban", list(LANGUAGES), index=0)
consent = st.checkbox("Yeh meri awaz hai, ya mujhe is ki ijazat hai")

if st.button("Translate karein", type="primary",
             disabled=not (api_key and file and consent)):
    if source == target:
        st.error("Do alag zabanein chunein.")
        st.stop()
    st.session_state.pop("result", None)
    box = st.empty()
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"input{Path(file.name).suffix.lower()}"
            path.write_bytes(file.getbuffer())
            key = (hashlib.sha256(file.getbuffer()).hexdigest(), LANGUAGES[source], api_key)
            result = dub(api_key, path, LANGUAGES[source], LANGUAGES[target], key, box)
            if path.suffix in VIDEO_TYPES:
                box.info("Video mein awaz lagai ja rahi hai...")
                result = add_audio_to_video(path, result)
            st.session_state.result = (result.name, result.read_bytes())
        box.empty()
    except Exception as error:
        box.error(f"Masla: {error}. Page refresh kiye baghair dobara button dabayein.")

if "result" in st.session_state:
    name, data = st.session_state.result
    st.success("Translation tayyar hai")
    if name.endswith(".mp4"):
        st.video(data)
    else:
        st.audio(data)
    st.download_button("Download karein", data, file_name=name)
