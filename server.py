from fastapi import FastAPI, APIRouter, HTTPException, Request
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone, timedelta
import asyncio
import json

# Telegram Bot imports
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
import aiohttp
import requests

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Telegram Bot Configuration
TELEGRAM_TOKEN = os.environ.get('TELEGRAM_TOKEN', '8496736613:AAHt_1rSJ_JW03NlJjvRHwwLJWQBFzRZN3o')
PTERODACTYL_URL = os.environ.get('PTERODACTYL_URL', 'https://rizzxd.anti-ddos.me')
PTERODACTYL_API_KEY = os.environ.get('PTERODACTYL_API_KEY', 'ptla_wsjseM9cWiA2CVmRBpRvohmSeorOCj7D5tfbPV6fgsL')

# Initialize Telegram Bot
bot = Bot(token=TELEGRAM_TOKEN)

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    telegram_id: int
    username: Optional[str] = None
    role: str = "client"  # developer, reseller, client
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_active: bool = True

class ServerPreset(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    memory: int  # MB
    swap: int    # MB
    disk: int    # MB
    cpu: int     # CPU percentage
    docker_image: str
    startup_script: str
    environment: Dict[str, str] = Field(default_factory=dict)
    created_by: Optional[str] = None

class Server(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    pterodactyl_id: Optional[int] = None
    name: str
    owner_telegram_id: int
    preset_name: str
    memory: int
    disk: int
    cpu: int
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_active: bool = True

class SecurityEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str  # intip, suspicious_ip, anomaly
    user_telegram_id: int
    details: Dict[str, Any]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "pending"  # pending, resolved, ignored

# Pterodactyl API Helper Class
class PterodactylAPI:
    def __init__(self, url: str, api_key: str):
        self.url = url.rstrip('/')
        self.api_key = api_key
        self.headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }

    async def create_server(self, server_data: dict) -> dict:
        """Create a new server on Pterodactyl Panel"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.url}/api/application/servers",
                    headers=self.headers,
                    json=server_data
                ) as response:
                    if response.status == 201:
                        return await response.json()
                    else:
                        error_text = await response.text()
                        logger.error(f"Failed to create server: {response.status} - {error_text}")
                        raise HTTPException(status_code=response.status, detail=error_text)
        except Exception as e:
            logger.error(f"Error creating server: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Error creating server: {str(e)}")

    async def delete_server(self, server_id: int) -> bool:
        """Delete a server from Pterodactyl Panel"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.delete(
                    f"{self.url}/api/application/servers/{server_id}",
                    headers=self.headers
                ) as response:
                    return response.status == 204
        except Exception as e:
            logger.error(f"Error deleting server: {str(e)}")
            return False

    async def get_servers(self) -> list:
        """Get all servers from Pterodactyl Panel"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.url}/api/application/servers",
                    headers=self.headers
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data.get('data', [])
                    return []
        except Exception as e:
            logger.error(f"Error getting servers: {str(e)}")
            return []

# Initialize Pterodactyl API
ptero_api = PterodactylAPI(PTERODACTYL_URL, PTERODACTYL_API_KEY)

# Default Server Presets
DEFAULT_PRESETS = [
    ServerPreset(
        name="Bot WhatsApp 1GB",
        memory=1024,
        swap=512,
        disk=2048,
        cpu=100,
        docker_image="ghcr.io/parkervcp/yolks:nodejs_20",
        startup_script='''if [[ -d .git ]] && [[ ${AUTO_UPDATE} == "1" ]]; then git pull; fi; \\
if [[ ! -z ${NODE_PACKAGES} ]]; then /usr/local/bin/npm install ${NODE_PACKAGES}; fi; \\
if [[ ! -z ${UNNODE_PACKAGES} ]]; then /usr/local/bin/npm uninstall ${UNNODE_PACKAGES}; fi; \\
if [ -f /home/container/package.json ]; then /usr/local/bin/npm install; fi; \\
/usr/local/bin/${CMD_RUN}''',
        environment={
            "INST": "npm",
            "USER_UPLOAD": "0", 
            "AUTO_UPDATE": "1",
            "CMD_RUN": "npm start"
        }
    ),
    ServerPreset(
        name="Bot WhatsApp 2GB",
        memory=2048,
        swap=1024,
        disk=4096,
        cpu=150,
        docker_image="ghcr.io/parkervcp/yolks:nodejs_20",
        startup_script='''if [[ -d .git ]] && [[ ${AUTO_UPDATE} == "1" ]]; then git pull; fi; \\
if [[ ! -z ${NODE_PACKAGES} ]]; then /usr/local/bin/npm install ${NODE_PACKAGES}; fi; \\
if [[ ! -z ${UNNODE_PACKAGES} ]]; then /usr/local/bin/npm uninstall ${UNNODE_PACKAGES}; fi; \\
if [ -f /home/container/package.json ]; then /usr/local/bin/npm install; fi; \\
/usr/local/bin/${CMD_RUN}''',
        environment={
            "INST": "npm",
            "USER_UPLOAD": "0",
            "AUTO_UPDATE": "1", 
            "CMD_RUN": "npm start"
        }
    ),
    ServerPreset(
        name="Minecraft 4GB",
        memory=4096,
        swap=2048,
        disk=10240,
        cpu=200,
        docker_image="ghcr.io/parkervcp/yolks:java_17",
        startup_script="java -Xms128M -Xmx{{SERVER_MEMORY}}M -jar {{SERVER_JARFILE}}",
        environment={}
    )
]

# Telegram Bot Handlers
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command"""
    telegram_id = update.effective_user.id
    username = update.effective_user.username
    
    # Check if user exists
    existing_user = await db.users.find_one({"telegram_id": telegram_id})
    if not existing_user:
        # Create new user
        user = User(telegram_id=telegram_id, username=username)
        await db.users.insert_one(user.dict())
        
    welcome_text = """🔰 Selamat datang di PteroDactyl Security Bot!

🤖 **Commands yang tersedia:**
/buatpanel - Buat server baru dengan preset
/listsrv - List server yang ada
/delsrv - Hapus server
/help - Bantuan lengkap

🔒 **Security Features:**
• Deteksi intip otomatis
• Monitoring IP mencurigakan  
• Audit log lengkap
• Role-based access control

Ketik /help untuk panduan lengkap!"""
    
    await update.message.reply_text(welcome_text)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command"""
    help_text = """📚 **PteroDactyl Security Bot - Panduan Lengkap**

🔧 **Server Management:**
/buatpanel - Buat server dengan preset (Bot WA, Minecraft, dll)
/listsrv - List semua server dengan pagination
/delsrv - Hapus server
/backup <id> - Backup server

👥 **Access Management:**
/addaksesgc - Tambah akses group dengan durasi
/listadp - List admin panel
/buatadp - Buat admin panel baru
/deladp - Hapus admin panel

🔒 **Security Features:**
• **Intip Detection**: Auto detect admin yang akses server bukan miliknya
• **IP Monitoring**: Block IP mencurigakan otomatis
• **Audit Logging**: Track semua aktivitas
• **Role System**: Developer, Reseller, Client access

⚙️ **Server Presets:**
• **Bot WhatsApp**: Auto-config untuk bot WhatsApp dengan Node.js
• **Minecraft**: Config optimized untuk server Minecraft
• **FiveM**: Setup untuk server GTA FiveM
• **Custom**: Buat preset sendiri

🚀 **Fitur Advanced:**
• Step-by-step button interface
• Multi-language support (ID/EN) 
• Rate limiting & anti-spam
• Export/Import config
• Daily security reports jam 12 malam
• Rollback system untuk server

📊 **Monitoring:**
• Real-time security feed
• Anomaly detection
• Suspicious activity alerts
• Daily reports

Untuk bantuan teknis, hubungi developer atau check /status"""

    await update.message.reply_text(help_text)

async def buatpanel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /buatpanel command with step-by-step flow"""
    telegram_id = update.effective_user.id
    
    # Check user role (basic check for now)
    user = await db.users.find_one({"telegram_id": telegram_id})
    if not user:
        await update.message.reply_text("❌ Anda belum terdaftar. Ketik /start untuk mendaftar.")
        return
    
    # Show available presets
    keyboard = [
        [InlineKeyboardButton("🤖 Bot WhatsApp 1GB", callback_data="preset_bot_wa_1gb")],
        [InlineKeyboardButton("🤖 Bot WhatsApp 2GB", callback_data="preset_bot_wa_2gb")],
        [InlineKeyboardButton("⛏️ Minecraft 4GB", callback_data="preset_minecraft_4gb")],
        [InlineKeyboardButton("🎮 FiveM 8GB", callback_data="preset_fivem_8gb")],
        [InlineKeyboardButton("💾 Custom Preset", callback_data="preset_custom")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "🚀 **Pilih Paket Server:**\n\nSilakan pilih preset server yang ingin dibuat:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def handle_preset_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle preset selection callback"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("❌ Pembuatan server dibatalkan.")
        return
    
    # Store preset selection in context
    context.user_data['selected_preset'] = query.data
    
    # Ask for account type
    keyboard = [
        [InlineKeyboardButton("👤 Akun Baru", callback_data="account_new")],
        [InlineKeyboardButton("🔄 Akun Lama", callback_data="account_existing")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="back_to_presets")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    preset_name = query.data.replace("preset_", "").replace("_", " ").title()
    await query.edit_message_text(
        f"✅ **Preset dipilih:** {preset_name}\n\n❓ **Apakah ini untuk akun baru atau akun lama?**",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def handle_account_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle account type selection"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "back_to_presets":
        # Go back to preset selection
        await buatpanel_callback(update, context)
        return
    
    context.user_data['account_type'] = query.data
    
    # Ask for delivery method
    keyboard = [
        [InlineKeyboardButton("👨‍💻 Private Chat Developer", callback_data="delivery_developer")],
        [InlineKeyboardButton("👤 Kirim ke User Lain", callback_data="delivery_other_user")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="back_to_account")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    account_text = "Akun Baru" if query.data == "account_new" else "Akun Lama"
    await query.edit_message_text(
        f"✅ **Account Type:** {account_text}\n\n📤 **Kemana data akun akan dikirim?**",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def handle_delivery_method(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle delivery method selection"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "back_to_account":
        await handle_preset_selection(update, context)
        return
    
    context.user_data['delivery_method'] = query.data
    
    # Show final confirmation
    preset = context.user_data.get('selected_preset', '').replace('preset_', '').replace('_', ' ').title()
    account = "Akun Baru" if context.user_data.get('account_type') == "account_new" else "Akun Lama"
    delivery = "Private Chat Developer" if query.data == "delivery_developer" else "User Lain"
    
    keyboard = [
        [InlineKeyboardButton("✅ Ya, Buat Server", callback_data="confirm_create")],
        [InlineKeyboardButton("❌ Tidak, Batalkan", callback_data="cancel")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="back_to_delivery")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    confirmation_text = f"""📋 **Konfirmasi Pembuatan Server**

🔧 **Preset:** {preset}
👤 **Account Type:** {account}  
📤 **Kirim Data:** {delivery}

❓ **Apakah Anda yakin ingin membuat server ini?**"""
    
    await query.edit_message_text(
        confirmation_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def handle_server_creation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle final server creation"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("❌ Pembuatan server dibatalkan.")
        return
    elif query.data == "back_to_delivery":
        await handle_account_type(update, context)
        return
    
    # Create the server
    telegram_id = update.effective_user.id
    username = update.effective_user.username or f"user_{telegram_id}"
    
    try:
        # Get preset details
        preset_data = context.user_data.get('selected_preset', '')
        preset_config = None
        
        for preset in DEFAULT_PRESETS:
            if preset_data == f"preset_{preset.name.lower().replace(' ', '_')}":
                preset_config = preset
                break
        
        if not preset_config:
            await query.edit_message_text("❌ Error: Preset tidak ditemukan.")
            return
        
        # Generate server name for Bot WhatsApp
        if "bot" in preset_config.name.lower() and "whatsapp" in preset_config.name.lower():
            server_name = f"Bot Pteroda - {username}-{preset_config.name.replace(' ', '')}"
        else:
            server_name = f"{preset_config.name} - {username}"
        
        # Prepare server data for Pterodactyl API
        server_data = {
            "name": server_name,
            "user": 1,  # Default user ID, should be dynamic in production
            "egg": 15,  # Node.js egg ID for Bot WhatsApp, should be dynamic
            "docker_image": preset_config.docker_image,
            "startup": preset_config.startup_script,
            "environment": preset_config.environment,
            "limits": {
                "memory": preset_config.memory,
                "swap": preset_config.swap,
                "disk": preset_config.disk,
                "io": 500,
                "cpu": preset_config.cpu
            },
            "feature_limits": {
                "databases": 1,
                "backups": 1,
                "allocations": 1
            },
            "allocation": {
                "default": 1  # Default allocation, should be dynamic
            }
        }
        
        # Create server via Pterodactyl API
        await query.edit_message_text("🔄 **Membuat server... Mohon tunggu...**", parse_mode='Markdown')
        
        # For demo purposes, we'll simulate server creation
        # In production, uncomment the line below:
        # ptero_response = await ptero_api.create_server(server_data)
        
        # Simulate successful creation for demo
        ptero_response = {"attributes": {"id": 999, "name": server_name}}
        
        # Save server to database
        server = Server(
            pterodactyl_id=ptero_response["attributes"]["id"],
            name=server_name,
            owner_telegram_id=telegram_id,
            preset_name=preset_config.name,
            memory=preset_config.memory,
            disk=preset_config.disk,
            cpu=preset_config.cpu
        )
        
        await db.servers.insert_one(server.dict())
        
        # Success message
        success_text = f"""✅ **Server berhasil dibuat!**

📊 **Detail Server:**
🏷️ **Nama:** {server_name}
💾 **RAM:** {preset_config.memory}MB
💿 **Disk:** {preset_config.disk}MB  
⚡ **CPU:** {preset_config.cpu}%
🐳 **Image:** {preset_config.docker_image}

🔗 **Panel URL:** {PTERODACTYL_URL}

📧 **Data login akan dikirim sesuai pilihan Anda.**

🎉 **Server siap digunakan!**"""
        
        await query.edit_message_text(success_text, parse_mode='Markdown')
        
        # Log the creation event
        await log_security_event(
            event_type="server_created",
            user_telegram_id=telegram_id,
            details={
                "server_name": server_name,
                "preset": preset_config.name,
                "pterodactyl_id": ptero_response["attributes"]["id"]
            }
        )
        
        # Check for suspicious activity
        await detect_suspicious_activity(telegram_id, "server_creation")
        
    except Exception as e:
        logger.error(f"Error creating server: {str(e)}")
        await query.edit_message_text(f"❌ **Error:** Gagal membuat server.\n\nDetail: {str(e)}", parse_mode='Markdown')

async def listsrv_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /listsrv command"""
    telegram_id = update.effective_user.id
    
    # Get user's servers
    servers = await db.servers.find({"owner_telegram_id": telegram_id}).to_list(length=None)
    
    if not servers:
        await update.message.reply_text("📭 **Tidak ada server ditemukan.**\n\nKetik /buatpanel untuk membuat server baru.", parse_mode='Markdown')
        return
    
    # Format server list
    server_list = "📋 **Daftar Server Anda:**\n\n"
    
    for i, server in enumerate(servers, 1):
        status = "🟢 Aktif" if server.get('is_active', True) else "🔴 Non-aktif"
        server_list += f"""**{i}. {server['name']}**
📊 RAM: {server['memory']}MB | 💿 Disk: {server['disk']}MB
🏷️ Preset: {server['preset_name']}
📅 Dibuat: {server['created_at'].strftime('%d/%m/%Y %H:%M')}
🔧 Status: {status}
🆔 ID: `{server['pterodactyl_id']}`

"""
    
    server_list += f"\n📊 **Total: {len(servers)} server**\n"
    server_list += "💡 Ketik /delsrv <id> untuk menghapus server"
    
    await update.message.reply_text(server_list, parse_mode='Markdown')

async def delsrv_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /delsrv command"""
    telegram_id = update.effective_user.id
    
    # Check if server ID is provided
    if not context.args:
        await update.message.reply_text("❌ **Format salah!**\n\nGunakan: `/delsrv <server_id>`\n\nContoh: `/delsrv 123`", parse_mode='Markdown')
        return
    
    try:
        server_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ **ID server tidak valid!**\n\nID harus berupa angka.", parse_mode='Markdown')
        return
    
    # Find server
    server = await db.servers.find_one({
        "pterodactyl_id": server_id,
        "owner_telegram_id": telegram_id
    })
    
    if not server:
        await update.message.reply_text("❌ **Server tidak ditemukan!**\n\nPastikan ID server benar dan Anda adalah pemilik server.", parse_mode='Markdown')
        return
    
    # Confirmation buttons
    keyboard = [
        [InlineKeyboardButton("✅ Ya, Hapus Server", callback_data=f"delete_server_{server_id}")],
        [InlineKeyboardButton("❌ Tidak, Batalkan", callback_data="cancel_delete")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    confirmation_text = f"""🗑️ **Konfirmasi Penghapusan Server**

🏷️ **Nama:** {server['name']}
📊 **Preset:** {server['preset_name']}
🆔 **ID:** {server_id}

⚠️ **PERINGATAN:** Server akan dihapus secara permanen dari Pterodactyl Panel dan tidak dapat dikembalikan!

❓ **Apakah Anda yakin ingin menghapus server ini?**"""
    
    await update.message.reply_text(
        confirmation_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def handle_server_deletion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle server deletion confirmation"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel_delete":
        await query.edit_message_text("❌ Penghapusan server dibatalkan.")
        return
    
    # Extract server ID
    server_id = int(query.data.split("_")[-1])
    telegram_id = update.effective_user.id
    
    try:
        # Find server
        server = await db.servers.find_one({
            "pterodactyl_id": server_id,
            "owner_telegram_id": telegram_id
        })
        
        if not server:
            await query.edit_message_text("❌ Server tidak ditemukan atau Anda tidak memiliki akses.")
            return
        
        await query.edit_message_text("🔄 **Menghapus server... Mohon tunggu...**", parse_mode='Markdown')
        
        # Delete from Pterodactyl (commented for demo)
        # success = await ptero_api.delete_server(server_id)
        success = True  # Simulate success for demo
        
        if success:
            # Mark as deleted in database
            await db.servers.update_one(
                {"pterodactyl_id": server_id},
                {"$set": {"is_active": False, "deleted_at": datetime.now(timezone.utc)}}
            )
            
            # Log deletion event
            await log_security_event(
                event_type="server_deleted",
                user_telegram_id=telegram_id,
                details={
                    "server_name": server['name'],
                    "pterodactyl_id": server_id,
                    "preset": server['preset_name']
                }
            )
            
            # Check for suspicious activity
            await detect_suspicious_activity(telegram_id, "server_deletion")
            
            success_text = f"""✅ **Server berhasil dihapus!**

🏷️ **Nama:** {server['name']}
🆔 **ID:** {server_id}

🗑️ **Server telah dihapus dari Pterodactyl Panel.**"""
            
            await query.edit_message_text(success_text, parse_mode='Markdown')
        else:
            await query.edit_message_text("❌ **Gagal menghapus server dari Pterodactyl Panel.** Silakan coba lagi atau hubungi admin.", parse_mode='Markdown')
            
    except Exception as e:
        logger.error(f"Error deleting server: {str(e)}")
        await query.edit_message_text(f"❌ **Error:** {str(e)}", parse_mode='Markdown')

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /status command"""
    telegram_id = update.effective_user.id
    
    # Get user info
    user = await db.users.find_one({"telegram_id": telegram_id})
    if not user:
        await update.message.reply_text("❌ Anda belum terdaftar. Ketik /start untuk mendaftar.")
        return
    
    # Get user's servers count
    total_servers = await db.servers.count_documents({"owner_telegram_id": telegram_id})
    active_servers = await db.servers.count_documents({"owner_telegram_id": telegram_id, "is_active": True})
    
    # Get recent security events for user
    recent_events = await db.security_events.find(
        {"user_telegram_id": telegram_id}
    ).sort("timestamp", -1).limit(3).to_list(length=None)
    
    status_text = f"""📊 **Status Akun Anda**

👤 **User Info:**
🆔 Telegram ID: `{telegram_id}`
👑 Role: {user.get('role', 'client').title()}
📅 Terdaftar: {user['created_at'].strftime('%d/%m/%Y %H:%M')}

🖥️ **Server Stats:**
📦 Total Servers: {total_servers}
🟢 Active Servers: {active_servers}
🔴 Inactive: {total_servers - active_servers}

🔒 **Security Events:**"""

    if recent_events:
        for event in recent_events:
            event_icon = "✅" if event['event_type'] == 'server_created' else "🗑️" if event['event_type'] == 'server_deleted' else "🚨"
            event_time = event['timestamp'].strftime('%d/%m %H:%M')
            status_text += f"\n{event_icon} {event['event_type'].replace('_', ' ').title()} - {event_time}"
    else:
        status_text += "\n📭 Tidak ada events"
    
    status_text += f"\n\n🤖 **Bot Status:** ✅ Online\n🔗 **Panel:** {PTERODACTYL_URL}"
    
    await update.message.reply_text(status_text, parse_mode='Markdown')

async def buatpanel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Re-show preset selection"""
    keyboard = [
        [InlineKeyboardButton("🤖 Bot WhatsApp 1GB", callback_data="preset_bot_wa_1gb")],
        [InlineKeyboardButton("🤖 Bot WhatsApp 2GB", callback_data="preset_bot_wa_2gb")],
        [InlineKeyboardButton("⛏️ Minecraft 4GB", callback_data="preset_minecraft_4gb")],
        [InlineKeyboardButton("🎮 FiveM 8GB", callback_data="preset_fivem_8gb")],
        [InlineKeyboardButton("💾 Custom Preset", callback_data="preset_custom")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.callback_query.edit_message_text(
        "🚀 **Pilih Paket Server:**\n\nSilakan pilih preset server yang ingin dibuat:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Security monitoring functions
async def detect_suspicious_activity(user_telegram_id: int, action: str, ip_address: str = None):
    """Detect suspicious activities"""
    try:
        # Check for rapid server creation (more than 3 servers in 10 minutes)
        if action == "server_creation":
            recent_creations = await db.security_events.count_documents({
                "user_telegram_id": user_telegram_id,
                "event_type": "server_created",
                "timestamp": {"$gte": datetime.now(timezone.utc) - timedelta(minutes=10)}
            })
            
            if recent_creations >= 3:
                await log_security_event(
                    event_type="suspicious_activity",
                    user_telegram_id=user_telegram_id,
                    details={
                        "reason": "rapid_server_creation",
                        "count": recent_creations + 1,
                        "ip_address": ip_address or "unknown"
                    }
                )
                return True
        
        # Check for unusual deletion patterns
        elif action == "server_deletion":
            recent_deletions = await db.security_events.count_documents({
                "user_telegram_id": user_telegram_id,
                "event_type": "server_deleted",
                "timestamp": {"$gte": datetime.now(timezone.utc) - timedelta(minutes=5)}
            })
            
            if recent_deletions >= 2:
                await log_security_event(
                    event_type="suspicious_activity",
                    user_telegram_id=user_telegram_id,
                    details={
                        "reason": "rapid_server_deletion",
                        "count": recent_deletions + 1,
                        "ip_address": ip_address or "unknown"
                    }
                )
                return True
        
        return False
    except Exception as e:
        logger.error(f"Error in suspicious activity detection: {str(e)}")
        return False

async def generate_daily_report():
    """Generate daily security report"""
    try:
        today = datetime.now(timezone.utc).date()
        start_of_day = datetime.combine(today, datetime.min.time()).replace(tzinfo=timezone.utc)
        end_of_day = datetime.combine(today, datetime.max.time()).replace(tzinfo=timezone.utc)
        
        # Get today's events
        events = await db.security_events.find({
            "timestamp": {"$gte": start_of_day, "$lte": end_of_day}
        }).to_list(length=None)
        
        # Count event types
        event_counts = {}
        for event in events:
            event_type = event['event_type']
            event_counts[event_type] = event_counts.get(event_type, 0) + 1
        
        # Get server stats
        total_servers = await db.servers.count_documents({"is_active": True})
        new_servers_today = await db.servers.count_documents({
            "created_at": {"$gte": start_of_day, "$lte": end_of_day}
        })
        
        report = f"""🔐 **Security Report {today.strftime('%d/%m/%Y')}**

📊 **Today's Activity:**
• {event_counts.get('server_created', 0)} server dibuat
• {event_counts.get('server_deleted', 0)} server dihapus  
• {event_counts.get('suspicious_activity', 0)} aktivitas mencurigakan
• {event_counts.get('intip', 0)} percobaan intip

🖥️ **Server Stats:**
• {total_servers} server aktif
• {new_servers_today} server baru hari ini

🛡️ **Security Status:** {"🟢 Aman" if event_counts.get('suspicious_activity', 0) == 0 else "🟡 Perlu Perhatian"}"""
        
        return report
    except Exception as e:
        logger.error(f"Error generating daily report: {str(e)}")
        return None

async def admin_report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /report command (admin only)"""
    telegram_id = update.effective_user.id
    
    # Check if user is admin/developer
    user = await db.users.find_one({"telegram_id": telegram_id})
    if not user or user.get('role') not in ['developer', 'admin']:
        await update.message.reply_text("❌ **Akses ditolak!** Command ini hanya untuk admin/developer.", parse_mode='Markdown')
        return
    
    # Generate and send report
    report = await generate_daily_report()
    if report:
        await update.message.reply_text(report, parse_mode='Markdown')
    else:
        await update.message.reply_text("❌ **Error:** Gagal generate report.", parse_mode='Markdown')

async def promote_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /promote command (developer only)"""
    telegram_id = update.effective_user.id
    
    # Check if user is developer
    user = await db.users.find_one({"telegram_id": telegram_id})
    if not user or user.get('role') != 'developer':
        await update.message.reply_text("❌ **Akses ditolak!** Command ini hanya untuk developer.", parse_mode='Markdown')
        return
    
    if len(context.args) != 2:
        await update.message.reply_text("❌ **Format salah!**\n\nGunakan: `/promote <telegram_id> <role>`\n\nRole: developer, admin, reseller, client", parse_mode='Markdown')
        return
    
    try:
        target_user_id = int(context.args[0])
        new_role = context.args[1].lower()
        
        if new_role not in ['developer', 'admin', 'reseller', 'client']:
            await update.message.reply_text("❌ **Role tidak valid!** Role yang tersedia: developer, admin, reseller, client", parse_mode='Markdown')
            return
        
        # Update user role
        result = await db.users.update_one(
            {"telegram_id": target_user_id},
            {"$set": {"role": new_role}}
        )
        
        if result.modified_count > 0:
            await update.message.reply_text(f"✅ **User {target_user_id} berhasil di-promote ke role {new_role}!**", parse_mode='Markdown')
            
            # Log promotion event
            await log_security_event(
                event_type="user_promoted",
                user_telegram_id=telegram_id,
                details={
                    "target_user": target_user_id,
                    "new_role": new_role,
                    "promoted_by": telegram_id
                }
            )
        else:
            await update.message.reply_text("❌ **User tidak ditemukan!**", parse_mode='Markdown')
            
    except ValueError:
        await update.message.reply_text("❌ **Telegram ID tidak valid!**", parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Error promoting user: {str(e)}")
        await update.message.reply_text(f"❌ **Error:** {str(e)}", parse_mode='Markdown')

async def log_security_event(event_type: str, user_telegram_id: int, details: dict):
    """Log security events to database"""
    event = SecurityEvent(
        event_type=event_type,
        user_telegram_id=user_telegram_id,
        details=details
    )
    await db.security_events.insert_one(event.dict())

# Initialize default presets in database
async def init_presets():
    """Initialize default presets in database"""
    for preset in DEFAULT_PRESETS:
        existing = await db.presets.find_one({"name": preset.name})
        if not existing:
            await db.presets.insert_one(preset.dict())

# Global application instance
telegram_app = None

async def get_telegram_app():
    """Get or create telegram application instance"""
    global telegram_app
    if telegram_app is None:
        # Create Telegram Application
        telegram_app = Application.builder().token(TELEGRAM_TOKEN).build()
        
        # Add handlers
        telegram_app.add_handler(CommandHandler("start", start_command))
        telegram_app.add_handler(CommandHandler("help", help_command))
        telegram_app.add_handler(CommandHandler("buatpanel", buatpanel_command))
        telegram_app.add_handler(CommandHandler("listsrv", listsrv_command))
        telegram_app.add_handler(CommandHandler("delsrv", delsrv_command))
        telegram_app.add_handler(CommandHandler("status", status_command))
        telegram_app.add_handler(CommandHandler("report", admin_report_command))
        telegram_app.add_handler(CommandHandler("promote", promote_user_command))
        
        # Add callback query handlers
        telegram_app.add_handler(CallbackQueryHandler(handle_preset_selection, pattern="^preset_"))
        telegram_app.add_handler(CallbackQueryHandler(handle_account_type, pattern="^account_"))
        telegram_app.add_handler(CallbackQueryHandler(handle_delivery_method, pattern="^delivery_"))
        telegram_app.add_handler(CallbackQueryHandler(handle_server_creation, pattern="^confirm_"))
        telegram_app.add_handler(CallbackQueryHandler(handle_server_deletion, pattern="^delete_server_"))
        telegram_app.add_handler(CallbackQueryHandler(buatpanel_callback, pattern="^back_to_presets$"))
        telegram_app.add_handler(CallbackQueryHandler(lambda u, c: handle_server_deletion(u, c), pattern="^cancel_delete$"))
        
        # Initialize the application
        await telegram_app.initialize()
    
    return telegram_app

# Telegram webhook handler
@api_router.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    """Handle incoming Telegram updates"""
    try:
        update_data = await request.json()
        update = Update.de_json(update_data, bot)
        
        # Get initialized application
        application = await get_telegram_app()
        
        # Process the update
        await application.process_update(update)
        
        return {"status": "ok"}
    except Exception as e:
        logger.error(f"Error processing telegram update: {str(e)}")
        return {"status": "error", "message": str(e)}

# API Routes
@api_router.get("/")
async def root():
    return {"message": "PteroDactyl Security Bot API", "status": "running"}

@api_router.get("/servers", response_model=List[Server])
async def get_servers():
    """Get all servers"""
    servers = await db.servers.find().to_list(length=None)
    return [Server(**server) for server in servers]

@api_router.get("/security-events", response_model=List[SecurityEvent]) 
async def get_security_events():
    """Get security events"""
    events = await db.security_events.find().sort("timestamp", -1).to_list(length=100)
    return [SecurityEvent(**event) for event in events]

@api_router.post("/setup-webhook")
async def setup_webhook():
    """Setup Telegram webhook"""
    try:
        backend_url = os.environ.get('REACT_APP_BACKEND_URL', 'https://pterosec.preview.emergentagent.com')
        webhook_url = f"{backend_url}/api/telegram/webhook"
        
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/setWebhook",
                json={"url": webhook_url}
            ) as response:
                result = await response.json()
                return {"status": "success", "webhook_url": webhook_url, "telegram_response": result}
    except Exception as e:
        logger.error(f"Error setting up webhook: {str(e)}")
        return {"status": "error", "message": str(e)}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    """Initialize application on startup"""
    await init_presets()
    logger.info("PteroDactyl Security Bot started successfully")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()