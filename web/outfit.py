"""Validated outfit plans shared by the text answer and its image."""
import json
from pydantic import BaseModel, ConfigDict, Field, ValidationError

class Outfit(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    top: str = Field(min_length=2, max_length=60)
    bottom: str = Field(min_length=2, max_length=60)
    shoes: str = Field(min_length=2, max_length=60)

class OutfitAnswer(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    answer: str = Field(min_length=1, max_length=1600)
    outfit: Outfit | None

SYSTEM = """You are a helpful clothing assistant. Return only JSON with exactly two keys:
answer (a short explanation string) and outfit (an object with top, bottom, shoes, or null).
For outfit requests, recommend ONE complete men's outfit. Each garment must be a brief English
color and garment description, under 60 characters. Include shoes. Honor the user's stated colors
and occasion. Choose a practical missing item if necessary. Use the same outfit in the answer;
do not list alternatives. For ordinary questions that do not request clothing advice, use outfit:null.
You cannot read the user's wardrobe. Do not claim these garments are owned. No markdown fences."""

def parse_answer(raw, finish):
    if finish != 'stop':
        raise ValueError('The outfit answer was cut short. Try a shorter request.')
    text=raw.strip()
    if text.startswith('```') and text.endswith('```'):
        text=text.split('\n',1)[-1].rsplit('```',1)[0].strip()
    try:
        result=OutfitAnswer.model_validate_json(text)
    except (ValueError, ValidationError) as exc:
        raise ValueError('The model did not return a complete outfit. Try again with a specific clothing request.') from exc
    outfit=result.outfit.model_dump() if result.outfit else None
    # Show the exact structured garments that drive the picture.
    answer=result.answer
    if outfit:
        answer='Top: '+outfit['top']+'\nBottom: '+outfit['bottom']+'\nShoes: '+outfit['shoes']+'\n\n'+answer
    return answer,outfit
