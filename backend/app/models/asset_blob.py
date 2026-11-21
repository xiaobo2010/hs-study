from sqlalchemy import ForeignKey, LargeBinary
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

BlobBytes = LargeBinary().with_variant(LONGBLOB, "mysql")


class AssetBlob(Base):
    __tablename__ = "asset_blobs"

    asset_id: Mapped[int] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(BlobBytes, nullable=False)
