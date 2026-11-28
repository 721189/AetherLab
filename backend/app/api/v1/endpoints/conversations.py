import json
from typing import Iterator, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from starlette.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.dependencies.auth import get_current_user
from app.dependencies.database import get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
)
from app.schemas.message import MessageCreate
from app.services.conversation_service import ConversationService
from app.services.project_service import ProjectService

router = APIRouter(
    prefix="/projects/{project_id}/conversations",
    tags=["Conversations"],
)


@router.post(
    "/",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversation",
    description=(
        "Creates a new conversation within a project to hold a message thread."
    ),
    response_description="Conversation created successfully",
)
def create_conversation(
    project_id: int,
    data: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Verify project ownership.
    project_service = ProjectService(db)
    if not project_service.get_project(project_id, current_user.id):
        raise HTTPException(status_code=404, detail="Project not found")

    service = ConversationService(db)
    return service.create_conversation(project_id, current_user.id, data)


@router.get(
    "/",
    response_model=List[ConversationResponse],
    summary="List conversations in a project",
    description=(
        "Returns a paginated list of non-archived conversations in a project, "
        "ordered by most recently updated."
    ),
    response_description="A list of the project's conversations",
)
def list_conversations(
    project_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project_service = ProjectService(db)
    if not project_service.get_project(project_id, current_user.id):
        raise HTTPException(status_code=404, detail="Project not found")

    service = ConversationService(db)
    return service.list_conversations(project_id, current_user.id, skip, limit)


@router.get(
    "/{conv_id}",
    response_model=ConversationResponse,
    summary="Get a conversation",
    description="Returns a single conversation owned by the authenticated user.",
    response_description="The requested conversation",
)
def get_conversation(
    project_id: int,
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = ConversationService(db)
    conv = service.get_conversation(
        conv_id, current_user.id, project_id
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.patch(
    "/{conv_id}",
    response_model=ConversationResponse,
    summary="Update a conversation",
    description="Updates editable fields (e.g. title) of a conversation.",
    response_description="The updated conversation",
)
def update_conversation(
    project_id: int,
    conv_id: int,
    data: ConversationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = ConversationService(db)
    conv = service.update_conversation(
        conv_id, current_user.id, project_id, data
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.delete(
    "/{conv_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive a conversation",
    description=(
        "Soft-deletes (archives) a conversation. It is hidden from queries but "
        "retained in the database."
    ),
    response_description="Conversation archived successfully",
)
def delete_conversation(
    project_id: int,
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Soft-delete (archive) a conversation. It is hidden from queries but
    retained in the database."""
    service = ConversationService(db)
    archived = service.archive_conversation(
        conv_id, current_user.id, project_id
    )
    if not archived:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return None


@router.post(
    "/{conv_id}/messages",
    response_model=dict,
    summary="Send a message and get a reply",
    description=(
        "Persists a user message, invokes the LLM (optionally configured by an "
        "agent) and persists the assistant reply. Returns both messages. When "
        "`agent_id` is provided the agent's model/temperature/max_tokens/system "
        "prompt drive the call."
    ),
    response_description="The persisted user and assistant messages",
)
def send_message(
    project_id: int,
    conv_id: int,
    message_data: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service = ConversationService(db)

    # Ensure the conversation exists and is owned by the caller.
    if not service.get_conversation(conv_id, current_user.id, project_id):
        raise HTTPException(status_code=404, detail="Conversation not found")

    result = service.send_message(
        conv_id,
        current_user.id,
        project_id,
        message_data.content,
        message_data.agent_id,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return result


@router.get(
    "/{conv_id}/messages",
    summary="List messages in a conversation",
    description=(
        "Returns a paginated slice of a conversation's messages (oldest first) "
        "as `{\"data\": [...], \"pagination\": {\"total\", \"skip\", \"limit\", "
        "\"next\", \"prev\"}}`."
    ),
    response_description="A paginated payload of messages",
)
def list_messages(
    project_id: int,
    conv_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return a paginated slice of a conversation's messages (oldest first).

    Responds with ``{"data": [...], "pagination": {"total", "skip", "limit",
    "next", "prev"}}``. The window is bounded by ``skip``/``limit`` so a
    conversation with thousands of messages never hydrates the entire history
    in one request.
    """
    service = ConversationService(db)
    messages = service.list_messages(
        conv_id, current_user.id, project_id, skip, limit
    )
    if messages is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return messages


@router.delete(
    "/{conv_id}/messages/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive a message",
    description=(
        "Soft-deletes (archives) a single message. It is hidden from the message "
        "list and pagination counts but retained in the database."
    ),
    response_description="Message archived successfully",
)
def archive_message(
    project_id: int,
    conv_id: int,
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Soft-delete (archive) a single message. It is hidden from the message
    list and pagination counts but retained in the database."""
    service = ConversationService(db)
    archived = service.archive_message(
        conv_id, current_user.id, project_id, message_id
    )
    if not archived:
        raise HTTPException(status_code=404, detail="Message not found")
    return None


@router.post(
    "/{conv_id}/messages/stream",
    summary="Stream a reply as server-sent events",
    description=(
        "Persists the user message and streams the assistant reply one `data` "
        "line per chunk over Server-Sent Events, ending with `data: [DONE]`. "
        "Ownership is asserted up front so non-owners get a 404 instead of an "
        "empty 200 stream. Accepts an optional `agent_id` in the body."
    ),
    response_description="A text/event-stream of reply deltas",
)
def stream_message(
    project_id: int,
    conv_id: int,
    message_data: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream the assistant reply as Server-Sent Events.

    The client receives one ``data`` line per token/chunk, plus a final
    ``data: [DONE]`` line. Ownership is asserted up front so non-owners get a
    404 instead of an empty 200 stream.
    """
    service = ConversationService(db)
    # Eager ownership check: fail fast with a 404 for non-owners.
    if not service.get_conversation(conv_id, current_user.id, project_id):
        raise HTTPException(status_code=404, detail="Conversation not found")

    exchange_stream = service.stream_chat(
        conv_id,
        current_user.id,
        project_id,
        message_data.content,
        message_data.agent_id,
    )

    def event_stream() -> Iterator[str]:
        try:
            for chunk in exchange_stream:
                payload = json.dumps({"delta": chunk})
                yield f"data: {payload}\n\n"
        finally:
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )