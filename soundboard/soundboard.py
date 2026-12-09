import os
import subprocess
import vlc
from dotenv import load_dotenv
from pathlib import Path
from pynput import keyboard
from pynput.keyboard import KeyCode, Key 
import soundcard
import soundfile
from typing import cast

_ = load_dotenv()

SINK_MIC = "virtual_mic"
SINK_HEADPHONES = "alsa_output.pci-0000_00_1f.3.analog-stereo"

def play_sound(filename: str="producertag.mp3"):
    mp3 = Path(__file__).parent / filename 

    # Play file to own headphones
    player = cast(vlc.MediaPlayer, vlc.MediaPlayer(mp3))
    player.play()

    env = os.environ.copy()
    env["PULSE_SINK"] = SINK_MIC

    # Play the MP3 into the virtual sink
    """
    _ = subprocess.Popen([
        "ffmpeg",
        "-loglevel", "error",
        "-re",
        "-i", str(mp3),
        "-f", "pulse",
        "-",
    ], env=env)
    """

def recorder():
    speaker = soundcard.default_speaker()
    mic = soundcard.get_microphone( # pyright: ignore[reportUnknownMemberType]
        id=str(speaker.name),
        include_loopback=True) 

    with mic.recorder(samplerate=48000) as recorder: # pyright: ignore[reportUnknownMemberType]
        print("Clipping")
        data = recorder.record(numframes=48000 * 5) # pyright: ignore[reportUnknownMemberType]

    soundfile.write("clip.wav", data, 48000)

    print("Clip saved")

def listener():
    def on_press(key: KeyCode | Key | None) -> bool | None:
        match key:
            case KeyCode(char="1"):
                play_sound()
            case _:
                pass

    def on_release():
        ...

    with keyboard.Listener(
        on_press=on_press,
        on_release=on_release) as listener:
        listener.join()

recorder()
listener()
