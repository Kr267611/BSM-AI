import { redirect } from "next/navigation";

/** The Departments page now lives in the FMS panel's Score tab. */
export default function DepartmentsPage() {
  redirect("/fms?tab=score");
}
