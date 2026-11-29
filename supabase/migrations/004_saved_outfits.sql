-- 004_saved_outfits.sql — "Lưu outfit" ở Studio (vai trò A). Chạy SAU 001, 002, 003.
-- Chỉ THÊM cột vào bảng outfits của C (002_outfit.sql), không đổi cột cũ → không ảnh hưởng code của C.
-- Idempotent: chạy lại nhiều lần không lỗi. RLS "outfits: chỉ chủ sở hữu" của 002 vẫn áp dụng.

alter table public.outfits add column if not exists reason   text check (char_length(reason) <= 500);
alter table public.outfits add column if not exists occasion text check (occasion in ('work', 'casual', 'date', 'party', 'sport'));

-- user_id trong 002 cho phép null; outfit lưu từ web luôn có chủ → chặn dòng mồ côi do lỗi code.
-- (NOT VALID: không kiểm tra lại các dòng cũ nếu C đã ghi dòng không có user_id.)
alter table public.outfits drop constraint if exists outfits_user_id_required;
alter table public.outfits add constraint outfits_user_id_required check (user_id is not null) not valid;
