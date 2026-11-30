import { Suspense } from "react";
import { StyleStudioView } from "@/components/style-studio/style-studio-view";

// Studio đọc ?style / ?seed / ?outfit bằng useSearchParams nên phải nằm trong <Suspense>.
export default function StudioPage() {
  return (
    <Suspense>
      <StyleStudioView />
    </Suspense>
  );
}
