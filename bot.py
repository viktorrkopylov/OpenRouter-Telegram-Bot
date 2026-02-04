import os
import logging
import json
import requests
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters, ContextTypes
)

load_dotenv()

TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
OPENROUTER_API_KEY = os.getenv('OPENROUTER_API_KEY')


logging.basicConfig(filename='bot.log', format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# Free models with friendly names
FREE_MODELS = {
    'Gemma 2 (Fast)': 'google/gemma-2-9b-it',
    'Llama 3.1 (Reasoning)': 'meta-llama/llama-3.1-8b-instruct',
    'Phi-3 Mini (Quick)': 'microsoft/phi-3-mini-128k-instruct',
    'Xiaomi': 'xiaomi/mimo-v2-flash',
    'DeepSeek (Advanced)': 'deepseek/deepseek-r1-distill-qwen-32b'
}
DEFAULT_MODEL = "deepseek/deepseek-r1-distill-qwen-32b:free"
DEFAULT_MODEL_NAME = "Deepseek"

# Per-chat history: {chat_id: list of messages}
history = {}

def get_model_keyboard():
    """Inline keyboard for model selection."""
    buttons = []
    for display_name, model_id in FREE_MODELS.items():
        buttons.append([InlineKeyboardButton(display_name, callback_data=f'model:{model_id}')])
    buttons.append([InlineKeyboardButton('Refresh Models', callback_data='refresh')])
    
    return InlineKeyboardMarkup(buttons)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    history[chat_id] = []  # Reset history
    context.chat_data['model'] = DEFAULT_MODEL  # Reset model
    keyboard = get_model_keyboard()
    await update.message.reply_text(
        '**Free AI Chat Bot**!\n\n'
        f'Current: `{DEFAULT_MODEL_NAME}`\n'
        '• Send messages → AI replies (history kept)\n'
        '• Click buttons below to switch models\n'
        '• Free tier: No cost, rate-limited\n\n'
        'Pick a model:',
        reply_markup=keyboard,
        parse_mode='Markdown'
    )


async def models(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show models keyboard anytime."""
    keyboard = get_model_keyboard()
    await update.message.reply_text('Choose a free model:', reply_markup=keyboard, parse_mode='Markdown')


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id

    data = query.data
    if data == 'refresh':   
        keyboard = get_model_keyboard()
        await query.edit_message_text('Choose a free model:', reply_markup=keyboard, parse_mode='Markdown')
        return

    if data.startswith('model:'):
        model_id = data[6:]
        context.chat_data['model'] = model_id
        display_name = next((name for name, mid in FREE_MODELS.items() if mid == model_id), model_id)
        await query.edit_message_text(
            f'✅ Switched to ``{display_name}`` \n\n'
            'Send a message to chat!',
            parse_mode='Markdown'
        )

async def clear_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    history[chat_id] = []
    await update.message.reply_text('History cleared!')

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    user_message = update.message.text

    if chat_id not in history:
        history[chat_id] = []

    history[chat_id].append({'role': 'user', 'content': user_message})
    await update.message.reply_chat_action('typing')

    model = context.chat_data.get('model', DEFAULT_MODEL)

    try:
        headers = {
            'Authorization': f'Bearer {OPENROUTER_API_KEY}',
            'Content-Type': 'application/json',
            'HTTP-Referer': 'https://t.me/veatek_bot',
            'X-Title': 'Free Telegram AI Bot',
        }

        data = {
            'model': model,
            'messages': history[chat_id][-20:],  # Limit context
            'stream': True,
            'temperature': 0.7,
        }

        response = requests.post(
            'https://openrouter.ai/api/v1/chat/completions',
            headers=headers,
            json=data
        )

        if response.status_code != 200:
            await update.message.reply_text(f'❌ API Error {response.status_code}')
            return

        full_response = ''
        for line in response.iter_lines():
            if line:
                line = line.decode('utf-8')
                if line.startswith('data: '):
                    data_str = line[6:]
                    if data_str == '[DONE]':
                        break
                    try:
                        chunk_data = json.loads(data_str)
                        delta = chunk_data['choices'][0]['delta'].get('content', '')
                        if delta:
                            full_response += delta
                            await update.message.reply_chat_action('typing')
                    except:
                        continue

        if full_response:
            history[chat_id].append({'role': 'assistant', 'content': full_response})
            await update.message.reply_text(full_response)
        else:
            await update.message.reply_text("No response. Try again.")

    except Exception as e:
        logger.error(f'Error: {e}')
        await update.message.reply_text('Error (rate limit?). Try /start.')

def main():
    if not all([TELEGRAM_TOKEN, OPENROUTER_API_KEY]):
        logger.error('Missing env vars!')
        return

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('models', models))
    app.add_handler(CommandHandler('clear', clear_history))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info('Bot starting...')
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()