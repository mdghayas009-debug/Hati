from moviepy.editor import *
from moviepy.audio.fx.all import audio_loop
from moviepy import vfx
from gtts import gTTS
import numpy as np
import os
from PIL import Image, ImageDraw, ImageFont

# =========================
# CONFIG
# =========================
FPS = 24
WIDTH, HEIGHT = 1920, 1080
SCENE_DURATION = 4
ENTRY_TIME = 1.0  # seconds for slide-in
NUM_RAINDROPS = 350
RAINDROP_LEN = 15

os.makedirs("output", exist_ok=True)

# =========================
# STORY (CHANGE ONLY THIS)
# =========================
story_lines = [
    "Ek hara bhara jungle tha",
    "Us jungle ka raja tha Hathi Raja",
    "Ek din tez baarish hui aur baadh aa gayi",
    "Sab jaanwar dar gaye, Hathi Raja ne madad ki",
    "Hathi Raja ne sabko bacha liya aur jungle khush ho gaya"
]

# =========================
# HINDI NARRATION (gTTS)
# =========================
narration_path = "narration.mp3"
if not os.path.exists(narration_path):
    tts = gTTS(text="। ".join(story_lines), lang="hi")
    tts.save(narration_path)

# =========================
# KEN BURNS + SLIDE ENTRY
# =========================

def animated_scene(img_path, duration):
    if not os.path.exists(img_path):
        # fallback color clip
        return ColorClip(size=(WIDTH, HEIGHT), color=(30, 120, 60)).set_duration(duration)

    clip = ImageClip(img_path).resize(height=HEIGHT).set_duration(duration)

    # zoom (Ken Burns)
    clip = clip.fx(vfx.resize, lambda t: 1 + 0.04 * t)

    # compute positions for slide from right to center over ENTRY_TIME
    start_x = WIDTH
    end_x = int((WIDTH - clip.w) / 2)

    def pos(t):
        frac = min(t / ENTRY_TIME, 1.0)
        x = int(start_x + (end_x - start_x) * frac)
        return (x, 'center')

    clip = clip.set_position(pos)

    # fade in/out
    clip = clip.fadein(0.7).fadeout(0.7)

    return clip

# =========================
# OPTIMIZED RAIN EFFECT (vectorized per-frame)
# =========================

def rain_effect(duration, num_drops=NUM_RAINDROPS, drop_len=RAINDROP_LEN):
    rng = np.random.default_rng()
    # random horizontal positions and initial y positions and speeds
    xs = rng.integers(0, WIDTH, size=num_drops)
    y0 = rng.integers(0, HEIGHT, size=num_drops)
    speeds = rng.uniform(200, 600, size=num_drops)  # pixels/sec

    def make_frame(t):
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        ys = (y0 + (speeds * t).astype(int)) % HEIGHT

        # for each drop, set vertical line of length drop_len
        # vectorized approach using broadcasting indices
        lengths = np.arange(drop_len)
        ys_expanded = ys[:, None] + lengths[None, :]
        ys_expanded = ys_expanded % HEIGHT

        xs_expanded = np.repeat(xs[:, None], drop_len, axis=1)

        frame[ys_expanded.flatten(), xs_expanded.flatten()] = [200, 200, 200]

        # slight blur by averaging with a shifted copy (cheap pseudo-blur)
        frame = np.minimum(255, frame + np.roll(frame, 1, axis=0) // 2)
        return frame

    return VideoClip(make_frame, duration=duration).set_opacity(0.18)

# =========================
# FLOOD WATER EFFECT
# =========================

def flood_effect(duration):
    def make_frame(t):
        water_height = int(HEIGHT * 0.25 + 20 * np.sin(t * 2))
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        frame[HEIGHT-water_height:HEIGHT, :] = [40, 90, 160]
        return frame

    return VideoClip(make_frame, duration=duration).set_opacity(0.25)

# =========================
# BUILD SCENES
# =========================
scene_files = [f"scenes/scene{i}.png" for i in range(1, 6)]
scenes = [animated_scene(img, SCENE_DURATION) for img in scene_files]
base_video = concatenate_videoclips(scenes, method="compose")

# =========================
# SUBTITLES (robust: tries TextClip, falls back to PIL)
# =========================

def create_subtitle_clip(text, start, duration):
    fontsize = 52
    margin = 100
    try:
        # try using TextClip (requires ImageMagick + fonts)
        txt = TextClip(
            text,
            fontsize=fontsize,
            font="Mangal",
            color="white",
            stroke_color="black",
            stroke_width=2,
            method="caption",
            size=(WIDTH - margin, None)
        ).set_position(("center", HEIGHT - 120)).set_start(start).set_duration(duration)
        return txt
    except Exception:
        # fallback: render via PIL into an image and return as ImageClip
        font_path = None
        # try to find a common fallback font
        possible_fonts = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
        for p in possible_fonts:
            if os.path.exists(p):
                font_path = p
                break

        font = ImageFont.truetype(font_path, fontsize) if font_path else ImageFont.load_default()
        img = Image.new("RGBA", (WIDTH, 200), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        w, h = draw.textsize(text, font=font)
        draw.text(((WIDTH - w) / 2, (200 - h) / 2), text, font=font, fill=(255, 255, 255, 255))
        clip = ImageClip(np.array(img)).set_position((0, HEIGHT - 200)).set_start(start).set_duration(duration)
        return clip

subs = []
start_time = 0.0
for line in story_lines:
    subs.append(create_subtitle_clip(line, start_time, SCENE_DURATION))
    start_time += SCENE_DURATION

# =========================
# AUDIO
# =========================
audio_tracks = []
if os.path.exists(narration_path):
    narration = AudioFileClip(narration_path).set_start(0)
    audio_tracks.append(narration)

if os.path.exists("audio/music.mp3"):
    music = AudioFileClip("audio/music.mp3").volumex(0.25)
    music = audio_loop(music, duration=base_video.duration)
    audio_tracks.append(music)

if os.path.exists("audio/rain.mp3"):
    rain_sfx = AudioFileClip("audio/rain.mp3").volumex(0.35)
    rain_sfx = audio_loop(rain_sfx, duration=base_video.duration)
    audio_tracks.append(rain_sfx)

if not audio_tracks:
    # create a silent audio clip to avoid ffmpeg warnings
    audio_tracks = [AudioArrayClip(np.zeros((1, 2)), fps=44100).set_duration(base_video.duration)]

final_audio = CompositeAudioClip(audio_tracks).set_duration(base_video.duration)

# =========================
# FINAL COMPOSITION
# =========================
rain = rain_effect(base_video.duration)
flood = flood_effect(base_video.duration)

final_video = CompositeVideoClip(
    [base_video, flood, rain, *subs],
    size=(WIDTH, HEIGHT)
).set_audio(final_audio)

# =========================
# EXPORT
# =========================
final_video.write_videofile(
    "output/Hathi_Raja_Final_Story.mp4",
    fps=FPS,
    codec="libx264",
    audio_codec="aac",
    preset="medium",
    threads=4
)