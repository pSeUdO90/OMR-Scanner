import { api, type AppSettings, type Exam, type Student } from "../src/api";

// Compile-only checks: callers must name the response shape before using it.
async function checkResponseTypes() {
  const students: Student[] = await api.get<Student[]>("/api/students");
  const exam: Exam = await api.put<Exam>("/api/exams/1/answer-key", {});
  const settings: AppSettings = await api.post<AppSettings>("/api/settings/logo", new FormData());
  const restored: AppSettings = await api.del<AppSettings>("/api/settings/logo");
  const unknownResponse = await api.get("/api/unknown");
  // @ts-expect-error Unspecified responses must remain unknown.
  unknownResponse.missingProperty;
  // @ts-expect-error An Exam response cannot be treated as a student list.
  const invalid: Student[] = await api.get<Exam>("/api/exams/1");
  return { students, exam, settings, restored, invalid };
}
void checkResponseTypes;
