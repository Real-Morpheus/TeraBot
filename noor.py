import os
import time
import shutil
import traceback
import logging
import json
import re
import requests
import asyncio
from threading import Thread
from urllib.parse import quote
from pyrogram.enums import ParseMode
from pyrogram import Client, filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait
from dotenv import load_dotenv
from flask import Flask, render_template
# Note: Ensure auth.py and utils/duration.py exist in your directory
try:
    from auth import add_authorized_user, remove_authorized_user, is_authorized, AUTHORIZED_USERS, AUTHORIZED_USERS_FILE
    from auth import BOT_OWNER_ID, get_authorized_users
    from utils.duration import get_video_duration, sanitize_filename
except ImportError:
    # Mocking imports if files are missing for single-file execution context
    # You should use your actual auth.py and utils/duration.py files
    def is_authorized(user_id): return True
    def add_authorized_user(user_id): return True
    def remove_authorized_user(user_id): return True
    def get_authorized_users(): return []
    def get_video_duration(path): return 0
    def sanitize_filename(name): return name
    AUTHORIZED_USERS = set()
    AUTHORIZED_USERS_FILE = "auth.json"
    BOT_OWNER_ID = 7014665654
    print("⚠️ Warning: 'auth' or 'utils' modules not found. Using mock functions.")

# Load environment variables
load_dotenv()
API_ID = int(os.getenv("API_ID", "20687211"))
API_HASH = os.getenv("API_HASH", "4523f58b045175baaeaf1ba29733f31c")
BOT_TOKEN = os.getenv("BOT_TOKEN", "8016048090:AAGXIPRmIOTyst6pvNLzFgeH__Ry_GWHoiQ")
BOT_OWNER_ID = int(os.getenv("BOT_OWNER_ID", "7014665654"))

# 🖇️ Terabox api (UPDATED)
TERABOX_API = os.getenv("TERABOX_API", "https://terabox-fastapi.lily445545.workers.dev/api?url=")

# 🔗 Channel button photo links
CHANNEL_NAME = os.getenv("CHANNEL_NAME", "⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/S4NCHITT")
WELCOME_URL = os.getenv("WELCOME_URL", "https://i.ibb.co/Qvh9NZr5/photo-6296137849816336338-c.jpg")
USER_URL = os.getenv("PHOTO_URL", "https://i.ibb.co/Qvh9NZr5/photo-6296137849816336338-c.jpg")
# ⭐ Read max size in MB default = 1900 MB
MAX_SIZE_MB = int(os.getenv("MAX_SIZE", 1900))
# 💥 Convert MB to bytes
MAX_SIZE = MAX_SIZE_MB * 1024 * 1024
# ▶️ Video Streaming Support
SUPPORTS_STREAMING = os.getenv("SUPPORTS_STREAMING", "True").lower() == "true"
HAS_SPOILER = os.getenv("HAS_SPOILER", "True").lower() == "true"

# Initialize Pyrogram client
bot = Client("terabox_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

# Constants
DOWNLOAD_DIR = "downloads"
PROGRESS_UPDATE_INTERVAL = 1  # 1 second interval for smoother progress

# Regex pattern for Terabox links
TERABOX_REGEX = r"https?://(?:www\.)?(teraboxlink\.com|terasharelink\.com|teraboxapp\.com|1024terabox\.com|terabox\.com|terasharelink\.com|terafileshare\.com|4funbox\.co|teraboxapp\.to|terabox\.app)/s/([a-zA-Z0-9_-]+)"

# Setup basic logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("terabox_bot")

# Add file logging handler
file_handler = logging.FileHandler('bot.log')
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(file_handler)
logger.setLevel(logging.INFO)

# Initialize Flask app
flask_app = Flask(__name__)

@flask_app.route('/')
def home():
    return "Bot is running"
    
Thread(target=lambda: flask_app.run(host="0.0.0.0", port=7860), daemon=True).start()

# Utility functions
def human_readable_size(size):
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0

def progress_bar(percentage, bar_length=20):
    """Fixed progress bar function"""
    filled = int(bar_length * percentage / 100)
    empty = bar_length - filled
    return "█" * filled + "░" * empty

async def edit_message(message, text):
    try:
        await message.edit_text(text, parse_mode=ParseMode.HTML)
    except FloodWait as e:
        await asyncio.sleep(e.value)
        await edit_message(message, text)
    except Exception as e:
        logger.error(f"Error editing message: {str(e)}")

async def delete_message(message):
    try:
        await message.delete()
    except Exception as e:
        logger.error(f"Error deleting message: {str(e)}")

def clean_directory(directory):
    try:
        if os.path.exists(directory):
            shutil.rmtree(directory)
            logger.info(f"🪥 Successfully cleaned your file: {directory}")
            return True
        else:
            logger.warning(f"⚠️ Directory does not exist: {directory}")
            return False
    except Exception as e:
        logger.error(f"❌ Error cleaning directory {directory}: {repr(e)}")
        logger.debug(traceback.format_exc())
        return False

def parse_aria2c_output(line):
    """Parse aria2c output to get download progress"""
    try:
        # Example: [#1c9b1b 20MiB/100MiB(20%) CN:1 DL:3.0MiB]
        match = re.search(r'\((\d+)%\)', line)
        if match:
            return int(match.group(1))
        return None
    except Exception:
        return None
        
# Terabox processing
async def process_terabox(user_id, terabox_url, msg):
    USER_DIR = os.path.join(DOWNLOAD_DIR, f"user_{user_id}_{int(time.time())}")
    os.makedirs(USER_DIR, exist_ok=True)

    try:
        # Show processing message
        await edit_message(
            msg,
            f"╭━◝━━━━━━━━━━━━◜━╮\n"
            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
            f"🔍 <b>Processing your link...</b>\n"
            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
        )
        
        # Fetch API data
        api_url = TERABOX_API + quote(terabox_url)
        logger.info(f"Requesting URL: {api_url}")
        
        try:
            response = requests.get(api_url)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.error(f"API Request Error: {e}")
            await edit_message(
                msg,
                f"❌ <b>API Error:</b> Failed to fetch link information\n"
                f"Error: {str(e)}"
            )
            await asyncio.sleep(5)
            await delete_message(msg)
            return False
            
        # Extract data using keys from the new API
        # keys: file_name, proxy_url, size_bytes, thumbnail
        try:
            file_name = data.get("file_name", "Unknown_File")
            download_url = data.get("proxy_url")
            file_size = data.get("size_bytes", 0)
            thumbnail_url = data.get("thumbnail")
        except Exception as e:
            logger.error(f"JSON Parsing Error: {e}")
            await edit_message(msg, "❌ Error parsing server response.")
            return False

        if not download_url:
            await edit_message(msg, "❌ <b>Error:</b> Could not retrieve download URL.")
            return False

        readable_size = human_readable_size(file_size)
        
        # Check file size
        if file_size > MAX_SIZE:
            await edit_message(
                msg,
                f"❌ <b>File Too Large:</b> {readable_size}\n"
                f"Max allowed: {human_readable_size(MAX_SIZE)}"
            )
            await asyncio.sleep(5)
            await delete_message(msg)
            return False
        
        file_path = os.path.join(USER_DIR, file_name)
        
        # Start download
        await edit_message(
            msg,
            f"╭━◝━━━━━━━━━━━━◜━╮\n"
            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
            f"📥 <b>Downloading:</b> <code>{file_name}</code>\n"
            f"📦 <b>Size:</b> {readable_size}\n"
            f"🔸 {progress_bar(0)} 🔸\n"
            f"🚀 <b>Progress:</b> 0%\n"
            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
        )
        
        # Download file with aria2c
        # Using the proxy_url provided by the new API
        command = [
            "aria2c", 
            "-x16", 
            "-s16",
            "--summary-interval=1",
            "--auto-file-renaming=false", 
            "--allow-overwrite=true",
            "--check-certificate=false",
            "--dir=" + USER_DIR, 
            "--out=" + file_name, 
            download_url
        ]
        
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT
        )
        
        # Track download progress with aria2c output
        last_reported_percent = 0
        start_time = time.time()
        timeout = 7200  # 2 hours timeout
        
        # Pattern to match aria2c progress output
        progress_pattern = re.compile(r'\((\d+)%\)')
        
        while True:
            # Check if process is still running
            if process.returncode is not None:
                break
                
            # Check timeout
            if time.time() - start_time > timeout:
                process.kill()
                await edit_message(msg, "❌ Download timed out (2 hours)")
                await asyncio.sleep(5)
                await delete_message(msg)
                return False
                
            # Read stdout line by line
            line = await process.stdout.readline()
            if not line:
                if process.returncode is not None:
                    break
                await asyncio.sleep(0.1)
                continue
                
            line = line.decode().strip()
            
            # Debug aria2c errors if any
            if "error" in line.lower() or "failed" in line.lower():
                logger.debug(f"Aria2c: {line}")

            percent_match = progress_pattern.search(line)
            
            if percent_match:
                percent = int(percent_match.group(1))
                # Update progress only when it changes significantly
                if percent > last_reported_percent + 4:
                    bar = progress_bar(percent)
                    try:
                        await edit_message(
                            msg,
                            f"╭━◝━━━━━━━━━━━━◜━╮\n"
                            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
                            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
                            f"📥 <b>Downloading:</b> <code>{file_name}</code>\n"
                            f"📦 <b>Size:</b> {readable_size}\n"
                            f"🔸 {bar} 🔸\n"
                            f"🚀 <b>Progress:</b> {percent}%\n"
                            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
                        )
                        last_reported_percent = percent
                    except Exception as e:
                        logger.error(f"Error updating progress: {str(e)}")
            
            await asyncio.sleep(0.1)
        
        # Wait for process to finish
        await process.wait()
        
        # Verify download
        if not os.path.exists(file_path) or os.path.getsize(file_path) < 1024:
            # Try to read log/error to explain why
            await edit_message(
                msg,
                f"❌ <b>Download Failed:</b>\n"
                f"File not found or empty.\n"
                f"The link might be expired or the proxy server is busy."
            )
            await asyncio.sleep(5)
            await delete_message(msg)
            return False
        
        # Prepare for upload
        await edit_message(
            msg,
            f"╭━◝━━━━━━━━━━━━◜━╮\n"
            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
            f"📤 <b>Uploading:</b> <code>{file_name}</code>\n"
            f"📦 <b>Size:</b> {readable_size}\n"
            f"🔸 {progress_bar(0)} 🔸\n"
            f"🚀 <b>Progress:</b> 0%\n"
            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
        )
        
        # Create caption and download button
        caption = (
            f"╭━◝━━━━━━━━━━━━◜━╮\n"
            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
            f"<pre>✅ Your File is Ready!</pre>\n\n"
            f"📂 <b>File:</b> <code>{file_name}</code>\n"
            f"📦 <b>Size:</b> {readable_size}\n"
            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
        )
        
        # Create inline keyboard with direct download button
        keyboard = InlineKeyboardMarkup([[  
            InlineKeyboardButton(f"🔗 Direct Download {readable_size}", url=download_url)  
        ]])
        
        # Handle Thumbnail
        thumb_path = os.path.join(USER_DIR, "thumb.jpg")
        if thumbnail_url:
            try:
                thumb_response = requests.get(thumbnail_url)
                if thumb_response.status_code == 200:
                    with open(thumb_path, "wb") as f:
                        f.write(thumb_response.content)
                else:
                    thumb_path = None
            except Exception as e:
                logger.warning(f"Thumbnail download failed: {str(e)}")
                thumb_path = None
        else:
            thumb_path = None
            
        # Upload progress callback
        last_upload_percent = 0
        
        async def progress_callback(current, total):
            nonlocal last_upload_percent
            percent = int(current * 100 / total)
            
            # Update every 5% or when it changes significantly
            if percent > last_upload_percent + 5 or percent == 100:
                bar = progress_bar(percent)
                try:
                    await edit_message(
                        msg,
                        f"╭━◝━━━━━━━━━━━━◜━╮\n"
                        f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
                        f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
                        f"📤 <b>Uploading:</b> <code>{file_name}</code>\n"
                        f"📦 <b>Size:</b> {readable_size}\n"
                        f"🔸 {bar} 🔸\n"
                        f"🚀 <b>Progress:</b> {percent}%\n"
                        f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨"
                    )
                    last_upload_percent = percent
                except Exception as e:
                    logger.error(f"Error updating upload progress: {str(e)}")
        
        try:
            # Calculate upload timeout based on file size
            upload_timeout = max(600, int(file_size / (50 * 1024 * 1024)) * 60 + 600)
            
            is_video = file_name.lower().endswith(('.mp4', '.mkv', '.mov', '.avi', '.flv', '.webm'))
            
            if is_video:
                duration = get_video_duration(file_path)
                if duration == 0:
                    duration = None
                
                await asyncio.wait_for(
                    msg.reply_video(
                        video=file_path,
                        caption=caption,
                        thumb=thumb_path if thumb_path and os.path.exists(thumb_path) else None,
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard,
                        progress=progress_callback,
                        duration=duration,
                        supports_streaming=SUPPORTS_STREAMING,
                        has_spoiler=HAS_SPOILER
                    ),
                    timeout=upload_timeout
                )
            else:
                await asyncio.wait_for(
                    msg.reply_document(
                        document=file_path,
                        caption=caption,
                        thumb=thumb_path if thumb_path and os.path.exists(thumb_path) else None,
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard,
                        progress=progress_callback
                    ),
                    timeout=upload_timeout
                )
        except asyncio.TimeoutError:
            logger.error(f"Upload timed out after {upload_timeout} seconds")
            await edit_message(msg, f"❌ <b>Upload Timeout:</b>\nUpload took too long.")
            await asyncio.sleep(5)
            await delete_message(msg)
            return False
        except Exception as e:
            logger.error(f"Upload failed: {str(e)}")
            await edit_message(msg, f"❌ <b>Upload Failed:</b>\n{str(e)}")
            await asyncio.sleep(5)
            await delete_message(msg)
            return False
        
        # Delete progress message after successful upload
        await delete_message(msg)
        return True
        
    except Exception as e:
        logger.error(f"Processing error: {str(e)}")
        await edit_message(msg, f"❌ <b>Critical Error:</b>\n{str(e)}")
        await asyncio.sleep(5)
        await delete_message(msg)
        return False
    finally:
        if clean_directory(USER_DIR):
            logger.info(f"🧹 Cleaned: {USER_DIR}")

# Start command handler
@bot.on_message(filters.command("start") & filters.private)
async def start_handler(client: Client, message: Message):
    caption = (
        "<pre>🔷🔹🔸♦️◈ 𝗧𝗘𝗥𝗔𝗕𝗢𝗫 𝗕𝗢𝗧 ◈♦️🔸🔹🔷</pre>\n\n"
        "📘 <b>How It Works:</b>\n"
        "➤ Paste your Terabox URL below 👇\n"
        "➤ The bot will fetch & send the file ⚡\n\n"
        "🌐 <b>Supported:</b> <i>(Tap the button below)</i>\n\n"
        "📦 <b>Limit:</b> <code>1.9GB</code>\n"
        "<pre>👨‍💻 Created by 𝐒𝐀𝐍𝐂𝐇𝐈𝐓</pre>"
    )

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 Supported Domains", callback_data="show_supported_domains")],
        [InlineKeyboardButton(CHANNEL_NAME, url=CHANNEL_URL)]
    ])

    try:
        await message.reply_photo(
            photo=WELCOME_URL,
            caption=caption,
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
    except FloodWait as e:
        await asyncio.sleep(e.value)
        await start_handler(client, message)

@bot.on_callback_query()
async def callback_query_handler(client, callback_query):
    try:
        if callback_query.data == "show_supported_domains":
            await callback_query.answer(
                "🌍 Supported Domains:\n"
                "💧 terabox.com\n"
                "💧 4funbox.co\n"
                "💧 terabox.app\n"
                "💧 teraboxapp.com\n"
                "💧 teraboxlink.com\n"
                "💧 terafileshare.com\n"
                "💧 terasharelink.com\n"
                "💧 1024terabox.com\n"
                "✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨\n\n"
                "⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™",
                show_alert=True
            )
    except FloodWait as e:
        await asyncio.sleep(e.value)
        await callback_query_handler(client, callback_query)

# ✅ Add user command
@bot.on_message(filters.command("adduser"))
async def add_user_cmd(client, message):
    if message.from_user.id != BOT_OWNER_ID:
        return await message.reply("🚫 You cannot run this command.")

    try:
        logger.info("Adduser command triggered")
        args = message.text.split()

        if len(args) < 2:
            return await message.reply("❌ Use: /adduser <user_id>")

        try:
            new_id = int(args[1])
        except ValueError:
            return await message.reply("❌ Invalid user ID! Enter a number.")

        result = add_authorized_user(new_id)

        if result:
            await message.reply(f"✅ User `{new_id}` Added!")
            try:
                await client.send_message(new_id, "✅ You've been added to the authorized user list.")
            except Exception as e:
                logger.warning(f"Couldn't message user {new_id}: {e}")
        else:
            await message.reply(f"ℹ️ User `{new_id}` was already added.")
    except Exception as e:
        logger.exception("Error in adduser")
        await message.reply(f"❌ Error: {str(e)}")

# ✅ Remove user command
@bot.on_message(filters.command("removeuser"))
async def remove_user_cmd(client, message):
    if message.from_user.id != BOT_OWNER_ID:
        return await message.reply("🚫 You cannot run this command.")

    try:
        logger.info("Removeuser command triggered")
        args = message.text.split()

        if len(args) < 2:
            return await message.reply("❌ Use: /removeuser <user_id>")

        try:
            uid = int(args[1])
        except ValueError:
            return await message.reply("❌ Invalid user ID! Enter a number.")

        result = remove_authorized_user(uid)

        if result:
            await message.reply(f"❎ User `{uid}` removed!")
        else:
            await message.reply(f"⚠️ User `{uid}` was not authorized.")
    except Exception as e:
        logger.exception("Error in removeuser")
        await message.reply(f"❌ Error: {str(e)}")

# ✅ Userlist command
@bot.on_message(filters.command("userlist"))
async def list_users(client, message):
    if message.from_user.id != BOT_OWNER_ID:
        return await message.reply("🚫 You cannot run this command.")

    try:
        users = get_authorized_users()
        if not users:
            return await message.reply("⚠️ There are no authorized users.")

        text = "👤 **Authorized User List:**\n═══════════════════════\n"
        for i, uid in enumerate(users, start=1):
            try:
                user = await client.get_users(uid)
                name = user.first_name or "No name"
                text += f"🔹 {i}. {name}\n🆔 {uid}\n\n"
            except Exception:
                text += f"🔹 {i}. Name not found\n🆔 {uid}\n\n"
        text += "═══════════════════════"

        developer = InlineKeyboardMarkup([[InlineKeyboardButton("💧𝐒𝐀𝐍𝐂𝐇𝐈𝐓 💦", url="https://t.me/S4NCHITT")]])
        
        try:
            await message.reply_photo(photo=USER_URL, caption=text, reply_markup=developer)
        except:
            await message.reply(text=text, reply_markup=developer, disable_web_page_preview=True)

    except Exception as e:
        logger.exception(f"❌ Error in /userlist: {str(e)}")
        await message.reply(f"❌ Error: {str(e)}")

# Message handler
@bot.on_message(filters.private & filters.text)
async def message_handler(client: Client, message: Message):
    user_id = message.from_user.id
    text = message.text.strip()

    if not is_authorized(user_id):
        await message.reply("🚫 You are not authorized to use this bot.")
        return

    if not re.match(TERABOX_REGEX, text):
        try:
            error_msg = await message.reply("❌ Please send a valid Terabox link")
            await asyncio.sleep(10)
            await error_msg.delete()
        except Exception:
            pass
        return

    try:
        msg = await message.reply(
            f"╭━◝━━━━━━━━━━━━◜━╮\n"
            f"⚡❍⊱❁ 𝐒𝐀𝐍𝐂𝐇𝐈𝐓 ™\n"
            f"╰━◞━━━━━━━━━━━━◟━╯\n\n"
            f"🔍 <b>Processing your link...</b>\n"
            f"✨❍⭕️━━━━━━━━━━━━━━━⭕️❍✨",
            parse_mode=ParseMode.HTML
        )
    except FloodWait as e:
        await asyncio.sleep(e.value)
        await message_handler(client, message)
        return

    await process_terabox(user_id, text, msg)

# Run the bot
if __name__ == "__main__":
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    logger.info("🚀 Starting Terabox Downloader Bot...")
    bot.run()
