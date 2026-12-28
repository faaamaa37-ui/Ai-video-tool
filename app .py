import os
import time
import json
import subprocess
import urllib.parse
import requests
import gradio as gr
from google import genai
from groq import Groq

# API Keys (Hugging Face Secrets या Colab में सेट करें)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

def get_audio_duration(audio_path):
    cmd = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_path
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        return float(result.stdout)
    except ValueError:
        return 10.0

def generate_srt_with_groq(audio_path, language):
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY सेट नहीं है। कृपया अपनी फ्री Groq API Key डालें।")
    client = Groq(api_key=GROQ_API_KEY)
    lang_code = "hi" if language == "Hindi" else "en"
    
    with open(audio_path, "rb") as file:
        transcription = client.audio.transcriptions.create(
            file=(os.path.basename(audio_path), file.read()),
            model="whisper-large-v3",
            language=lang_code,
            response_format="srt"
        )
    srt_path = "subtitles.srt"
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(transcription)
    return srt_path

def generate_scene_prompts(idea, style, num_scenes, language):
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY सेट नहीं है। कृपया अपनी फ्री Gemini API Key डालें।")
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    style_desc = {
        "2D Cartoon": "2D flat vector cartoon illustration style, vibrant colors, clean lines",
        "3D Pixar Style": "3D Disney Pixar animation style, cinematic lighting, rich textures, expressive",
        "Anime": "High quality Japanese anime art style, Studio Ghibli and Makoto Shinkai inspired, detailed background"
    }[style]

    prompt = f"""
    User Idea ({language}): {idea}
    Create exactly {num_scenes} sequential visual scene descriptions in English for a short vertical video.
    Every scene prompt MUST strictly follow this visual art style: {style_desc}.
    Keep each prompt under 25 words, descriptive, and safe.
    Return ONLY a valid JSON list of strings. Example: ["scene 1 prompt", "scene 2 prompt"]
    """
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    text = response.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(text)

def download_images(prompts, width, height):
    image_paths = []
    for idx, p in enumerate(prompts):
        encoded = urllib.parse.quote(p)
        url = f"https://pollinations.ai{encoded}?width={width}&height={height}&model=flux&nologo=true&seed={idx+42}"
        img_data = requests.get(url, timeout=60).content
        path = f"scene_{idx}.jpg"
        with open(path, "wb") as handler:
            handler.write(img_data)
        image_paths.append(path)
    return image_paths

def create_video(idea, style, length_choice, quality, language, audio_file, caption_style, gemini_key_input, groq_key_input):
    global GEMINI_API_KEY, GROQ_API_KEY
    if gemini_key_input.strip():
        GEMINI_API_KEY = gemini_key_input.strip()
    if groq_key_input.strip():
        GROQ_API_KEY = groq_key_input.strip()

    if not audio_file:
        raise gr.Error("कृपया अपनी वॉइस फाइल (.mp3 या .wav) अपलोड करें!")

    # रेजोल्यूशन सेट करना
    width, height = (1080, 1920) if quality == "1080p (Full HD)" else (720, 1280)
    
    # लंबाई और सीन की संख्या तय करना
    audio_dur = get_audio_duration(audio_file)
    target_dur = 10.0 if length_choice == "10 Seconds" else 50.0
    final_dur = min(audio_dur, target_dur) if audio_dur > 2 else target_dur
    num_scenes = 3 if length_choice == "10 Seconds" else 10
    dur_per_scene = final_dur / num_scenes

    # 1. सबटाइटल बनाना
    srt_path = generate_srt_with_groq(audio_file, language)

    # 2. सीन प्रॉम्प्ट्स बनाना
    prompts = generate_scene_prompts(idea, style, num_scenes, language)

    # 3. फ्री AI इमेजेज डाउनलोड करना
    images = download_images(prompts, width, height)

    # 4. हर इमेज से मोशन क्लिप बनाना (Zoom Effect)
    clip_paths = []
    fps = 25
    frames = int(dur_per_scene * fps)
    for idx, img in enumerate(images):
        clip_out = f"clip_{idx}.mp4"
        zoom_expr = "min(zoom+0.0015,1.15)" if idx % 2 == 0 else "if(lte(zoom,1.0),1.15,max(1.001,zoom-0.0015))"
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", img,
            "-vf", f"scale={width*2}:{height*2},zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}",
            "-t", str(dur_per_scene), "-c:v", "libx264", "-pix_fmt", "yuv420p", clip_out
        ]
        subprocess.run(cmd, check=True)
        clip_paths.append(clip_out)

    # क्लिप्स को जोड़ना
    with open("concat.txt", "w") as f:
        for c in clip_paths:
            f.write(f"file '{c}'\n")

    raw_video = "raw_combined.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", raw_video], check=True)

    # 5. कैप्शन स्टाइल तय करना
    caption_styles = {
        "Bold Yellow (Viral Shorts)": "FontName=Noto Sans Devanagari,FontSize=18,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=60",
        "Classic White Box": "FontName=Noto Sans Devanagari,FontSize=16,PrimaryColour=&H00FFFFFF,BackColour=&H80000000,BorderStyle=3,Outline=1,Alignment=2,MarginV=60",
        "Neon Cyan Glow": "FontName=Noto Sans Devanagari,FontSize=18,PrimaryColour=&H00FFFF00,OutlineColour=&H00FF0080,BorderStyle=1,Outline=2,Alignment=2,MarginV=60"
    }
    selected_style = caption_styles[caption_style]

    # 6. वॉइस और कैप्शन जोड़कर फाइनल वीडियो रेंडर करना
    final_output = f"final_short_{int(time.time())}.mp4"
    final_cmd = [
        "ffmpeg", "-y", "-i", raw_video, "-i", audio_file,
        "-vf", f"subtitles={srt_path}:force_style='{selected_style}'",
        "-c:v", "libx264", "-c:a", "aac", "-shortest", final_output
    ]
    subprocess.run(final_cmd, check=True)
    return final_output

# Gradio Web UI
with gr.Blocks(title="Free AI Shorts Generator", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🎬 Free AI Cartoon / Anime Shorts Generator")
    gr.Markdown("अपना आइडिया लिखें, अपनी वॉइस अपलोड करें और 10s या 50s का वीडियो पाएं।")
    
    with gr.Row():
        with gr.Column():
            idea_input = gr.Textbox(label="आपका आइडिया या प्रॉम्प्ट (Hindi या English)", placeholder="उदाहरण: एक बहादुर छोटे रोबोट की कहानी जो जंगल में खो जाता है...", lines=3)
            with gr.Row():
                style_input = gr.Dropdown(["2D Cartoon", "3D Pixar Style", "Anime"], value="3D Pixar Style", label="वीडियो स्टाइल")
                length_input = gr.Dropdown(["10 Seconds", "50 Seconds"], value="10 Seconds", label="वीडियो की लंबाई")
            with gr.Row():
                quality_input = gr.Dropdown(["720p (Fast)", "1080p (Full HD)"], value="720p (Fast)", label="क्वालिटी")
                lang_input = gr.Dropdown(["Hindi", "English"], value="Hindi", label="वॉइस और कैप्शन भाषा")
            caption_input = gr.Dropdown(
                ["Bold Yellow (Viral Shorts)", "Classic White Box", "Neon Cyan Glow"],
                value="Bold Yellow (Viral Shorts)", label="कैप्शन स्टाइल"
            )
            audio_input = gr.Audio(type="filepath", label="अपनी वॉइस अपलोड करें (.mp3 / .wav)")
            
            with gr.Accordion("🔑 Free API Keys (एक बार सेट करें)", open=False):
                gemini_key = gr.Textbox(label="Google Gemini API Key (Free at https://google.com)", type="password")
                groq_key = gr.Textbox(label="Groq API Key (Free at https://groq.com)", type="password")
                
            generate_btn = gr.Button("🚀 वीडियो जनरेट करें", variant="primary")
            
        with gr.Column():
            video_output = gr.Video(label="आपका तैयार वीडियो")

    generate_btn.click(
        fn=create_video,
        inputs=[idea_input, style_input, length_input, quality_input, lang_input, audio_input, caption_input, gemini_key, groq_key],
        outputs=video_output
    )

if __name__ == "__main__":
    demo.launch()
