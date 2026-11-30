import { beforeEach, describe, expect, it, vi } from "vitest";
import { AUTH_ERROR_KEYS, authErrorKey, callbackErrorKey } from "@/lib/auth/errors";
import en from "@/messages/en.json";
import vi_ from "@/messages/vi.json";

const sb = {
  auth: {
    exchangeCodeForSession: vi.fn(),
    verifyOtp: vi.fn(),
  },
};
vi.mock("@/lib/auth/supabase-server", () => ({ createSupabaseServer: async () => sb }));

const { GET } = await import("@/app/auth/callback/route");

function call(query: string) {
  return GET(new Request(`https://momo.example/auth/callback${query}`, { headers: { host: "momo.example", "x-forwarded-proto": "https" } }));
}
const location = (r: Response) => r.headers.get("location");

describe("lỗi đăng nhập → thông báo", () => {
  it("mã lỗi Supabase thường gặp", () => {
    expect(authErrorKey({ code: "invalid_credentials" })).toBe("invalidCredentials");
    expect(authErrorKey({ code: "email_not_confirmed" })).toBe("emailNotConfirmed");
    expect(authErrorKey({ code: "user_already_exists" })).toBe("emailExists");
    expect(authErrorKey({ code: "over_email_send_rate_limit" })).toBe("rateLimited");
    expect(authErrorKey({ code: "email_address_not_authorized" })).toBe("emailNotAuthorized");
    expect(authErrorKey({ name: "AuthRetryableFetchError" })).toBe("network");
    expect(authErrorKey({ status: 429 })).toBe("rateLimited");
    expect(authErrorKey(new Error("lạ"))).toBe("unknown");
    expect(authErrorKey(null)).toBe("unknown");
  });

  it("lỗi Supabase gắn trên URL callback", () => {
    expect(callbackErrorKey(new URLSearchParams("error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired"))).toBe("linkExpired");
    expect(callbackErrorKey(new URLSearchParams("error=access_denied"))).toBe("denied");
    expect(callbackErrorKey(new URLSearchParams("error=server_error&error_description=Link+expired"))).toBe("linkExpired");
    expect(callbackErrorKey(new URLSearchParams("code=abc"))).toBeNull();
  });

  it("mọi khóa lỗi đều có câu chữ ở cả tiếng Việt và tiếng Anh", () => {
    for (const k of AUTH_ERROR_KEYS) {
      expect(vi_.login.errors[k], `vi ${k}`).toBeTruthy();
      expect(en.login.errors[k], `en ${k}`).toBeTruthy();
    }
  });
});

describe("GET /auth/callback", () => {
  beforeEach(() => {
    sb.auth.exchangeCodeForSession.mockReset().mockResolvedValue({ error: null });
    sb.auth.verifyOtp.mockReset().mockResolvedValue({ error: null });
  });

  it("code hợp lệ → về trang `next`", async () => {
    const r = await call("?code=abc&next=%2Fstudio");
    expect(sb.auth.exchangeCodeForSession).toHaveBeenCalledWith("abc");
    expect(location(r)).toBe("https://momo.example/studio?login=1");
  });

  it("chặn open redirect qua `next`", async () => {
    expect(location(await call("?code=abc&next=%2F%2Fevil.com"))).toBe("https://momo.example/?login=1");
  });

  it("link đặt lại mật khẩu dạng token_hash → trang đặt mật khẩu mới", async () => {
    const r = await call("?token_hash=th&type=recovery&next=%2Fprofile");
    expect(sb.auth.verifyOtp).toHaveBeenCalledWith({ type: "recovery", token_hash: "th" });
    expect(location(r)).toBe("https://momo.example/login?mode=reset&login=1");
  });

  it("link đặt lại mật khẩu dạng code → next=/login?mode=reset được giữ nguyên", async () => {
    expect(location(await call("?code=abc&next=%2Flogin%3Fmode%3Dreset"))).toBe("https://momo.example/login?mode=reset&login=1");
  });

  it("Supabase báo link hết hạn trên URL → /login?error=linkExpired (không gọi Supabase)", async () => {
    const r = await call("?error=access_denied&error_code=otp_expired&error_description=expired");
    expect(location(r)).toBe("https://momo.example/login?error=linkExpired");
    expect(sb.auth.exchangeCodeForSession).not.toHaveBeenCalled();
  });

  it("mở link ở trình duyệt khác (thiếu code verifier) → linkInvalid", async () => {
    sb.auth.exchangeCodeForSession.mockResolvedValue({ error: { code: "bad_code_verifier", message: "x" } });
    expect(location(await call("?code=abc"))).toBe("https://momo.example/login?error=linkInvalid");
  });

  it("không có code / token → linkInvalid", async () => {
    expect(location(await call(""))).toBe("https://momo.example/login?error=linkInvalid");
  });
});
