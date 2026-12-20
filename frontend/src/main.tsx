import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter } from "react-router-dom";
import App from "./App";
import { SessionProvider } from "./session";
import "./styles.css";
import { ToastProvider } from "./ui";

// HashRouter keeps page addresses after a "#", so refreshing a page never collides with the API's own paths.
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <HashRouter>
      <ToastProvider>
        <SessionProvider>
          <App />
        </SessionProvider>
      </ToastProvider>
    </HashRouter>
  </StrictMode>,
);
