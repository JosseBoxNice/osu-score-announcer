import socket
import json
import struct
import uuid
import requests
import os
import subprocess
from typing import Any
from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

CLIENT_ID = "1535919032849530901"
CLIENT_SECRET: str | None = os.getenv("CLIENT_SECRET") 
IPC_PATH = "/run/user/1000/.flatpak/com.discordapp.Discord/xdg-run/discord-ipc-0"
SINK_NAME = "virtual_mic"

def play_sound(filename: str="producertag.mp3"):
    mp3 = Path(__file__).parent / filename 

    env = os.environ.copy()
    env["PULSE_SINK"] = SINK_NAME

    # Play the MP3 into the virtual sink
    subprocess.Popen([
        "ffmpeg",
        "-loglevel", "error",
        "-re",
        "-i", str(mp3),
        "-f", "pulse",
        "-",
    ], env=env)

def listen(sock: socket.socket):
    print("Listening for Discord RPC messages...")

    while True:
        opcode, data = receive_message(sock)

        print("\n--- RPC MESSAGE ---")
        print(f"Opcode: {opcode}")
        print(json.dumps(data, indent=4))

        state = data["data"]["state"]

        if state == "VOICE_CONNECTED":
            break

    play_sound()

def authenticate(sock: socket.socket, access_token:str):
    nonce = str(uuid.uuid4())

    send_command(
        sock,
        "AUTHENTICATE",
        nonce,
        {
            "access_token": access_token,
        },
    )

    _, data = receive_message(sock)

    print("Authentication response:")
    print(json.dumps(data, indent=4))

def exchange_code(client_id: str, client_secret: str | None, code: str):
    response = requests.post(
        "https://discord.com/api/oauth2/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "authorization_code",
            "code": code,
        },
        timeout=10,
    )

    response.raise_for_status()

    data = response.json()

    return data["access_token"]

def send_command(
    sock: socket.socket,
    command: str,
    nonce: str,
    args: dict[str, Any],
    evt: str | None = None,
):
    payload = {
        "cmd": command,
        "nonce": nonce,
        "args": args,
    }

    if evt is not None:
        payload["evt"] = evt

    payload_bytes = json.dumps(
        payload,
        separators=(",", ":"),
    ).encode("utf-8")

    header = struct.pack(
        "<II",
        1,
        len(payload_bytes),
    )

    sock.sendall(header + payload_bytes)


def recv_exact(sock: socket.socket, size: int):
    data = b""

    while len(data) < size:
        chunk = sock.recv(size - len(data))

        if not chunk:
            raise ConnectionError("Discord closed the connection")

        data += chunk

    return data

def receive_message(sock: socket.socket):
    header = recv_exact(sock, 8)

    opcode, length = struct.unpack("<II", header)

    payload = recv_exact(sock, length)

    data: dict[str, Any] = json.loads(payload.decode("utf-8"))

    return opcode, data

def send_handshake(sock: socket.socket, client_id: str):
    payload = {
        "v": 1,
        "client_id": client_id
    }

    payload = json.dumps(
        payload,
        separators=(",", ":")
    ).encode("utf-8")

    header = struct.pack(
        "<II",
        0,
        len(payload)
    )

    sock.sendall(header + payload)

def connect_to_IPC(IPC_path: str):

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(IPC_path)

    return sock



sock = connect_to_IPC(IPC_PATH)

print("Connected to Discord")

send_handshake(sock, CLIENT_ID)

print("Handsahke sent")

opcode, data = receive_message(sock)

print("Response from handshake")
print("Opcode:", opcode)
print("Data:", data)

nonce = str(uuid.uuid4())

send_command(
    sock,
    "AUTHORIZE",
    nonce,
    {
        "client_id": CLIENT_ID,
        "scopes": ["rpc", "identify"],
    },
)

opcode, data = receive_message(sock)

print("Response from authorization")
print("Opcode:", opcode)
print(json.dumps(data, indent=4))

authorization_code = data["data"]["code"]

access_token = exchange_code(CLIENT_ID, CLIENT_SECRET, authorization_code)

print("Got access token")

authenticate(sock, access_token)

nonce = str(uuid.uuid4())

send_command(
    sock,
    "SUBSCRIBE",
    nonce,
    {},
    "VOICE_CONNECTION_STATUS",
)

opcode, data = receive_message(sock)

print("Response from authorization")
print("Opcode:", opcode)
print(json.dumps(data, indent=4))

listen(sock)

sock.close()

