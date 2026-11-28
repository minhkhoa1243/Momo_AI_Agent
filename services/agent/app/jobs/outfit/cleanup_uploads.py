"""Xóa ảnh cũ hơn 24 giờ trong bucket private `user-uploads` (NĐ 356/2025 — dữ liệu cá nhân).

Hỗ trợ duyệt đệ quy mọi thư mục con (`<user_id>/<file>.jpg`) và phân trang (> 1000 object).
Chạy định kỳ mỗi giờ bằng GitHub Actions (`.github/workflows/outfit-jobs.yml`) hoặc chạy tay:
    uv run --extra cloud python -m app.jobs.outfit.cleanup_uploads --max-age-hours 24
"""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.outfit.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

PAGE_SIZE = 1000
DELETE_BATCH_SIZE = 100


def collect_expired_paths(
    storage_bucket: Any,
    cutoff: datetime,
    prefix: str = "",
) -> list[str]:
    """Recursively list a Supabase Storage bucket (with pagination) and return expired file paths."""
    expired: list[str] = []
    offset = 0
    while True:
        items = storage_bucket.list(prefix, {"limit": PAGE_SIZE, "offset": offset}) or []
        if not items:
            break
        for obj in items:
            name = obj.get("name")
            if not name:
                continue
            full_path = f"{prefix}/{name}" if prefix else name
            # In Supabase Storage API, folder entries have id=None and metadata=None
            if obj.get("id") is None and obj.get("metadata") is None:
                expired.extend(collect_expired_paths(storage_bucket, cutoff, prefix=full_path))
                continue
            created_raw = obj.get("created_at") or obj.get("updated_at")
            if not created_raw:
                continue
            try:
                created_at = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00"))
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=UTC)
            except ValueError:
                logger.debug("Skipping object with unparseable timestamp: %s (%r)", full_path, created_raw)
                continue
            if created_at < cutoff:
                expired.append(full_path)
        if len(items) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return expired


def cleanup_expired_uploads(
    max_age_hours: int = 24,
    dry_run: bool = False,
    storage_bucket: Any = None,
) -> int:
    s = get_settings()
    bucket_name = s.supabase_bucket_uploads
    if storage_bucket is None:
        if not (s.supabase_url and s.supabase_service_role_key):
            logger.warning("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY chưa cấu hình — bỏ qua dọn user-uploads.")
            return 0
        from supabase import create_client

        sb = create_client(s.supabase_url, s.supabase_service_role_key)
        storage_bucket = sb.storage.from_(bucket_name)

    cutoff = datetime.now(UTC) - timedelta(hours=max_age_hours)
    to_delete = collect_expired_paths(storage_bucket, cutoff)

    if not to_delete:
        logger.info("Bucket '%s': không có ảnh quá %d giờ.", bucket_name, max_age_hours)
        return 0

    if dry_run:
        logger.info("[dry-run] Sẽ xóa %d ảnh cũ trong '%s': %s", len(to_delete), bucket_name, to_delete[:10])
        return len(to_delete)

    for i in range(0, len(to_delete), DELETE_BATCH_SIZE):
        storage_bucket.remove(to_delete[i : i + DELETE_BATCH_SIZE])
    logger.info("Đã xóa %d ảnh quá %d giờ trong bucket '%s'.", len(to_delete), max_age_hours, bucket_name)
    return len(to_delete)


def main() -> None:
    ap = argparse.ArgumentParser(description="Clean up expired personal photos in Supabase user-uploads bucket")
    ap.add_argument("--max-age-hours", type=int, default=24)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cleanup_expired_uploads(max_age_hours=args.max_age_hours, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
