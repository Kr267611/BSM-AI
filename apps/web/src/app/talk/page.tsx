import { Suspense } from "react";
import { TalkWindow } from "@/components/Talk";

/** The Windows app's small voice window (Ctrl+M). */
export default function Page() {
  return (
    <Suspense>
      <TalkWindow />
    </Suspense>
  );
}
