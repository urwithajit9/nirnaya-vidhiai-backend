import textwrap

from django.db import transaction
from pypdf import PdfReader
from rest_framework.exceptions import ValidationError

from api.models import UserDocument, UserPassage
from api.services.vector_service import VectorService

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES = 100
MAX_PASSAGES = 400
MAX_DOCUMENTS = 20
PASSAGE_CHARS = 900  # same size as the public documents


def read_passages(file):
    """Return (page count, [(page number, text)]) or raise a message the user can act on."""
    try:
        reader = PdfReader(file)
        if reader.is_encrypted:
            raise ValidationError("This PDF is password protected. Upload an unlocked copy.")
        page_count = len(reader.pages)
        if page_count > MAX_PAGES:
            raise ValidationError(f"This PDF has {page_count} pages. The limit is {MAX_PAGES}.")
        passages = [
            (number, part)
            for number, page in enumerate(reader.pages, 1)
            for part in textwrap.wrap((page.extract_text() or "").replace("\x00", ""), PASSAGE_CHARS)
        ]
    except ValidationError:
        raise
    except Exception as exc:  # pypdf raises many error types on damaged files
        raise ValidationError("This file could not be read as a PDF.") from exc

    if not passages:
        raise ValidationError("No text was found. Scanned PDFs are not supported yet.")
    if len(passages) > MAX_PASSAGES:
        raise ValidationError("This PDF holds too much text. Upload the relevant part only.")
    return page_count, passages


# shortcut: indexed during the request, move to a background job if larger files are needed
def add_document(user_id, file):
    if file.size > MAX_FILE_BYTES:
        raise ValidationError("The file is larger than 10 MB.")
    if UserDocument.objects.filter(user_id=user_id).count() >= MAX_DOCUMENTS:
        raise ValidationError(f"You can keep {MAX_DOCUMENTS} documents. Delete one first.")

    page_count, passages = read_passages(file)
    embeddings = VectorService.get_model().encode([text for _, text in passages])

    with transaction.atomic():
        document = UserDocument.objects.create(
            user_id=user_id, filename=file.name[:200], page_count=page_count
        )
        UserPassage.objects.bulk_create(
            UserPassage(document=document, page=page, content=text, embedding=embedding)
            for (page, text), embedding in zip(passages, embeddings)
        )
    return document
