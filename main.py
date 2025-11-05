from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from PIL import Image, ImageDraw, ImageFont
import textwrap
import io
import base64
import aiohttp
import asyncio
from datetime import datetime

app = FastAPI(title="Quote Sticker API", version="1.0.0")

# Pydantic models for request/response
class MessageEntity(BaseModel):
    type: str
    offset: int
    length: int

class UserPhoto(BaseModel):
    small_file_id: Optional[str] = None
    small_photo_unique_id: Optional[str] = None
    big_file_id: Optional[str] = None
    big_photo_unique_id: Optional[str] = None

class MessageSender(BaseModel):
    id: int
    name: str
    username: Optional[str] = None
    type: str
    photo: Optional[UserPhoto] = None

class ReplyMessage(BaseModel):
    name: str
    text: str
    chatId: int

class QuoteMessage(BaseModel):
    chatId: int
    text: str
    avatar: bool = True
    from_: MessageSender
    entities: List[MessageEntity] = []
    replyMessage: Optional[ReplyMessage] = None

    class Config:
        fields = {'from_': 'from'}

class QuoteRequest(BaseModel):
    type: str = "quote"
    format: str = "png"
    backgroundColor: str = "#1b1429"
    messages: List[QuoteMessage]

class SimpleQuoteRequest(BaseModel):
    messages: List[Dict[str, Any]]
    background_color: str = "#1b1429"
    text_color: str = "#ffffff"
    width: int = 800

class FontManager:
    def __init__(self):
        self.fonts = {}
        self.load_fonts()
    
    def load_fonts(self):
        try:
            # Try to load system fonts
            self.fonts['bold'] = ImageFont.truetype("arialbd.ttf", 16)
            self.fonts['normal'] = ImageFont.truetype("arial.ttf", 14)
            self.fonts['small'] = ImageFont.truetype("arial.ttf", 12)
        except:
            # Fallback to default font
            default_font = ImageFont.load_default()
            self.fonts['bold'] = default_font
            self.fonts['normal'] = default_font
            self.fonts['small'] = default_font
    
    def get_font(self, font_type='normal'):
        return self.fonts.get(font_type, self.fonts['normal'])

font_manager = FontManager()

class QuoteGenerator:
    def __init__(self):
        self.avatar_size = (50, 50)
        self.padding = 20
        self.line_height = 20
        self.name_color = "#ffffff"
        self.text_color = "#cccccc"
        self.reply_color = "#666666"
        self.border_radius = 15
    
    async def generate_quote(self, request: QuoteRequest) -> bytes:
        """Generate quote sticker from detailed request"""
        return await self._generate_from_messages(request.messages, request.backgroundColor)
    
    async def generate_simple_quote(self, request: SimpleQuoteRequest) -> bytes:
        """Generate quote sticker from simple request"""
        return await self._generate_from_simple_messages(
            request.messages, 
            request.background_color,
            request.text_color,
            request.width
        )
    
    async def _generate_from_messages(self, messages: List[QuoteMessage], bg_color: str) -> bytes:
        # Calculate total height needed
        total_height = self.padding * 2
        for message in messages:
            total_height += await self._calculate_message_height(message)
        
        # Create image
        width = 800
        height = max(600, total_height)
        image = Image.new('RGB', (width, height), color=bg_color)
        draw = ImageDraw.Draw(image)
        
        # Draw messages
        y_offset = self.padding
        for message in messages:
            y_offset = await self._draw_message(draw, message, y_offset, width)
            y_offset += 20  # Space between messages
        
        return await self._image_to_bytes(image)
    
    async def _generate_from_simple_messages(self, messages: List[Dict], bg_color: str, text_color: str, width: int) -> bytes:
        total_height = self.padding * 2
        for message in messages:
            total_height += await self._calculate_simple_message_height(message, width)
        
        height = max(400, total_height)
        image = Image.new('RGB', (width, height), color=bg_color)
        draw = ImageDraw.Draw(image)
        
        y_offset = self.padding
        for message in messages:
            y_offset = await self._draw_simple_message(draw, message, y_offset, width, text_color)
            y_offset += 15
        
        return await self._image_to_bytes(image)
    
    async def _calculate_message_height(self, message: QuoteMessage) -> int:
        height = 0
        # Sender name
        height += self.line_height
        
        # Message text
        text = message.text
        wrapped_text = textwrap.wrap(text, width=80)
        height += len(wrapped_text) * self.line_height
        
        # Reply message if exists
        if message.replyMessage:
            height += self.line_height * 2
        
        return height + 10  # Add some padding
    
    async def _calculate_simple_message_height(self, message: Dict, width: int) -> int:
        height = 0
        sender = message.get('sender', 'Unknown')
        text = message.get('text', '')
        
        # Sender name
        height += self.line_height
        
        # Message text
        chars_per_line = width // 10  # Rough estimate
        wrapped_text = textwrap.wrap(text, width=chars_per_line)
        height += len(wrapped_text) * self.line_height
        
        return height + 10
    
    async def _draw_message(self, draw: ImageDraw.Draw, message: QuoteMessage, y_offset: int, width: int) -> int:
        # Draw sender name
        sender_name = message.from_.name
        if message.from_.username:
            sender_name += f" (@{message.from_.username})"
        
        draw.text(
            (self.padding, y_offset),
            sender_name,
            fill=self.name_color,
            font=font_manager.get_font('bold')
        )
        y_offset += self.line_height
        
        # Draw message text
        text = message.text
        wrapped_text = textwrap.wrap(text, width=80)
        for line in wrapped_text:
            draw.text(
                (self.padding, y_offset),
                line,
                fill=self.text_color,
                font=font_manager.get_font('normal')
            )
            y_offset += self.line_height
        
        # Draw reply message if exists
        if message.replyMessage:
            y_offset += 5
            reply_text = f"↪ {message.replyMessage.name}: {message.replyMessage.text}"
            wrapped_reply = textwrap.wrap(reply_text, width=70)
            for line in wrapped_reply:
                draw.text(
                    (self.padding + 10, y_offset),
                    line,
                    fill=self.reply_color,
                    font=font_manager.get_font('small')
                )
                y_offset += self.line_height - 5
        
        return y_offset
    
    async def _draw_simple_message(self, draw: ImageDraw.Draw, message: Dict, y_offset: int, width: int, text_color: str) -> int:
        sender = message.get('sender', 'Unknown')
        text = message.get('text', '')
        
        # Draw sender name
        draw.text(
            (self.padding, y_offset),
            f"{sender}:",
            fill=self.name_color,
            font=font_manager.get_font('bold')
        )
        y_offset += self.line_height
        
        # Draw message text
        chars_per_line = width // 10
        wrapped_text = textwrap.wrap(text, width=chars_per_line)
        for line in wrapped_text:
            draw.text(
                (self.padding + 10, y_offset),
                line,
                fill=text_color,
                font=font_manager.get_font('normal')
            )
            y_offset += self.line_height
        
        return y_offset
    
    async def _image_to_bytes(self, image: Image.Image) -> bytes:
        bio = io.BytesIO()
        image.save(bio, 'PNG', optimize=True)
        bio.seek(0)
        return bio.getvalue()

quote_generator = QuoteGenerator()

# API endpoints
@app.post("/quote")
async def create_quote(request: QuoteRequest):
    """Create a quote sticker with detailed formatting"""
    try:
        image_data = await quote_generator.generate_quote(request)
        return Response(content=image_data, media_type="image/png")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating quote: {str(e)}")

@app.post("/quote/simple")
async def create_simple_quote(request: SimpleQuoteRequest):
    """Create a simple quote sticker"""
    try:
        image_data = await quote_generator.generate_simple_quote(request)
        return Response(content=image_data, media_type="image/png")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating quote: {str(e)}")

@app.get("/quote/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

# Example usage endpoint
@app.get("/quote/example")
async def get_example_quote():
    """Get an example quote sticker"""
    example_request = SimpleQuoteRequest(
        messages=[
            {
                "sender": "Ong Bot ★",
                "text": "Ong Word Chain Bot - I won the game out of 2 players! Total words: 10"
            },
            {
                "sender": "Player",
                "text": "Longest word: Edomitish from Ong Bot ★ Game length: 00:02:07"
            }
        ]
    )
    
    image_data = await quote_generator.generate_simple_quote(example_request)
    return Response(content=image_data, media_type="image/png")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
