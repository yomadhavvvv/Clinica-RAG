import { useState } from "react";

export function ThemePicker() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? "system");

  function changeTheme(next: string) {
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try {
      localStorage.setItem("clinicarag-theme", next);
    } catch {
      // The choice still applies to this page if storage is unavailable.
    }
  }

  return (
    <label className="theme-picker">
      <span aria-hidden="true">Theme</span>
      <select aria-label="Theme" value={theme} onChange={(e) => changeTheme(e.target.value)}>
        <option value="system">System</option>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
      </select>
    </label>
  );
}
