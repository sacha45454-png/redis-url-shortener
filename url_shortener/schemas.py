"""Pydantic-модели запросов и ответов API."""
from pydantic import BaseModel, HttpUrl


class LinkCreate(BaseModel):
    url: HttpUrl


class LinkCreated(BaseModel):
    code: str
    short_url: str


class LinkInfo(BaseModel):
    code: str
    url: str
