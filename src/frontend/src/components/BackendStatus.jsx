import { useEffect, useState } from "react";
import { checkBackendHealth } from "../services/api";

export default function BackendStatus() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    let active = true;

    const check = async () => {
      try {
        await checkBackendHealth();

        if (active) {
          setStatus("online");
        }
      } catch {
        if (active) {
          setStatus("offline");
        }
      }
    };

    check();

    const interval = setInterval(check, 30000);

    return () => {
      active = false;
      clearInterval(interval);
    };
  }, []);

  const statusConfig = {
    checking: {
      label: "Checking backend...",
      className: "checking",
    },
    online: {
      label: "Backend connected",
      className: "online",
    },
    offline: {
      label: "Backend disconnected",
      className: "offline",
    },
  };

  const current = statusConfig[status];

  return (
    <div className={`backend-status ${current.className}`}>
      <span className="backend-status-dot" />
      <span>{current.label}</span>
    </div>
  );
}