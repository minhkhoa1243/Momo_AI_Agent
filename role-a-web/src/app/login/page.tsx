import { Suspense } from "react";
import { LoginView } from "@/components/profile/login-view";

// LoginView đọc ?next / ?mode / ?error bằng useSearchParams nên phải nằm trong <Suspense>.
export default function LoginPage() {
  return (
    <Suspense>
      <LoginView />
    </Suspense>
  );
}
