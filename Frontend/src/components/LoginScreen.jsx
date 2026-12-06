import { useState } from "react";
import { api } from "../api";
import { Alert, Button, Field } from "./ui";
import { inputClass } from "./constants";

export default function LoginScreen({ onDone }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.login(password);
      onDone();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-linear-to-br from-blue-50 via-indigo-50 to-purple-50 flex items-center justify-center p-4">
      <form onSubmit={submit} className="bg-white rounded-xl shadow-sm border border-gray-200 p-6 w-full max-w-sm space-y-4">
        <h1 className="text-xl font-bold text-gray-800">AI Question Generator</h1>
        <Field label="Password">
          <input type="password" autoFocus required autoComplete="current-password" className={inputClass}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Alert>{error}</Alert>
        <Button type="submit" loading={busy} className="w-full">Log in</Button>
      </form>
    </div>
  );
}
