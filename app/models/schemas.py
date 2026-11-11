from typing import Any, Literal
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    code: str
    name: str
    base_url: str
    incoming_path: str = "/api/whatsapp/incoming"
    api_key: str | None = None
    gateway_secret: str | None = None
    enabled: bool = True


class ProjectUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    incoming_path: str | None = None
    api_key: str | None = None
    gateway_secret: str | None = None
    enabled: bool | None = None


class CompanyOnboard(BaseModel):
    code: str
    name: str
    agent_url: str
    incoming_path: str = "/inbound"
    business_number: str
    display_name: str | None = None
    enabled: bool = True


class NumberUpdate(BaseModel):
    display_name: str | None = None
    enabled: bool | None = None
    provider: str | None = None
    phone_number_id: str | None = None
    waba_id: str | None = None
    provider_key: str | None = None
    webhook_secret: str | None = None


class NumberCreate(BaseModel):
    business_number: str
    display_name: str | None = None
    enabled: bool = True
    provider: str = "ada"
    phone_number_id: str | None = None
    waba_id: str | None = None
    provider_key: str | None = None
    webhook_secret: str | None = None


class VoiceCallRequest(BaseModel):
    action: Literal["connect", "pre_accept", "accept", "reject", "terminate"]
    to: str | None = None
    call_id: str | None = None
    session: dict[str, Any] | None = None
    answer: dict[str, Any] | str | None = None
    biz_opaque_callback_data: str | None = None


class VoicePermissionRequest(BaseModel):
    to: str
    template: dict[str, Any] | None = None
    body: dict[str, Any] | None = None


class BindingCreate(BaseModel):
    project_code: str
    business_number: str
    menu_label: str
    menu_description: str | None = None
    route_keywords: list[str] = Field(default_factory=list)
    menu_order: int = 100
    enabled: bool = True


class BindingUpdate(BaseModel):
    menu_label: str | None = None
    menu_description: str | None = None
    route_keywords: list[str] | None = None
    menu_order: int | None = None
    enabled: bool | None = None


class SessionActivate(BaseModel):
    business_number: str
    customer_number: str
    project_code: str
    ttl_minutes: int | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class SessionEnd(BaseModel):
    business_number: str
    customer_number: str


class ProjectMessageBase(BaseModel):
    to_number: str
    from_number: str | None = None


class TemplateRequest(ProjectMessageBase):
    template_name: str
    template_lang: str = "en"
    template_data: list[str] = Field(default_factory=list)
    header_type: str | None = None
    header: str | None = None
    template_button: list[list[str]] | None = None


class TextRequest(ProjectMessageBase):
    text: str
    channel: str = "FLOW"


class ListItem(BaseModel):
    title: str
    description: str | None = None


class ListRequest(ProjectMessageBase):
    text: str
    list_title: str
    items: list[str | ListItem]
    channel: str = "FLOW"


class ButtonRequest(ProjectMessageBase):
    text: str
    buttons: list[str]
    header_type: str | None = "text"
    header: str | None = "Confirmation"
    footer: str | None = ""
    channel: str = "FLOW"


class MediaRequest(ProjectMessageBase):
    media_type: Literal["image", "video", "document", "audio"]
    media_url: str
    text: str = ""
    channel: str = "FLOW"


class MultiMessageItem(BaseModel):
    type: Literal["template", "text", "media", "list", "button"]
    text: str | None = None
    mediaType: str | None = None
    mediaUrl: str | None = None
    buttons: list[str] | None = None
    listTitle: str | None = None
    listData: list[Any] | None = None
    templateName: str | None = None
    templateLang: str | None = None
    templateData: list[str] | None = None
    headerType: str | None = None
    header: str | None = None
    templateButton: list[list[str]] | None = None
    footer: str | None = None
    channel: str | None = None


class MultiMessageRequest(ProjectMessageBase):
    messages: list[MultiMessageItem]


class SendMessageRequest(BaseModel):
    type: Literal["text", "template", "list", "button"]
    to_number: str
    from_number: str | None = None
    text: str | None = None
    channel: str = "FLOW"
    template_name: str | None = None
    template_lang: str = "en"
    template_data: list[str] = Field(default_factory=list)
    header_type: str | None = None
    header: str | None = None
    template_button: list[list[str]] | None = None
    list_title: str | None = None
    items: list[str | ListItem] = Field(default_factory=list)
    buttons: list[str] = Field(default_factory=list)
    footer: str | None = ""


class WebhookRegistrationRequest(BaseModel):
    callback_url: str
    events: list[str] = Field(default_factory=list)
    secret: str | None = None
    enabled: bool = True


class VoiceTranscribeRequest(BaseModel):
    media_url: str
    media_mime: str = "audio/ogg"
    callback_url: str | None = None


class VoiceSynthesizeRequest(BaseModel):
    text: str
    language: str = "en-US"
    voice: str | None = None


class VoiceSendRequest(BaseModel):
    to_number: str
    from_number: str | None = None
    text: str
    language: str = "en-US"
    voice: str | None = None
    channel: str = "FLOW"
