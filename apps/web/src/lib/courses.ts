import { useEffect, useState } from "react";
import { api } from "./studio-api";

export type Course = {
  id: string;
  title: string;
  description: string | null;
  status: string;
  current_version_id: string | null;
  version_no: number | null;
  version_state: string | null;
  created_at: string;
  updated_at: string;
};

export function courseState(course: Course) {
  return course.version_state ?? course.status;
}

export function useCourseCatalog() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  function reload() {
    setError("");
    setLoading(true);
    setAttempt(value => value + 1);
  }

  useEffect(() => {
    let active = true;
    void api<Course[]>("/courses").then(rows => {
      if (active) setCourses(rows);
    }).catch((failure: Error) => {
      if (active) setError(failure.message);
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [attempt]);

  return { courses, loading, error, reload };
}
