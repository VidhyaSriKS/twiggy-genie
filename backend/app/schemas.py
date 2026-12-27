from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4)
    name: str = "Twiggy User"
    address: str = "12th Main, Indiranagar"
    city: str = "Bengaluru"
    diet: str = "veg"  # veg | jain | eggetarian | nonveg
    allergens: List[str] = Field(default_factory=list)
    budget: int = 500


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    diet: Optional[str] = None
    allergens: Optional[List[str]] = None
    budget: Optional[int] = None


class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = 500


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str


class ChatMessageRequest(BaseModel):
    message: str
    history: List[dict] = Field(default_factory=list)
