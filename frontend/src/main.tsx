import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource/im-fell-english/400.css";
import "@fontsource/im-fell-english/400-italic.css";
import App from "./App";
import "./index.css";
import { initTheme } from "./theme/useTheme";

initTheme();

// After a deploy, an open tab still points at the old page chunks, which are gone. Reload once to
// pick up the new build instead of showing a blank page (at most once a minute, so it can't loop).
window.addEventListener("vite:preloadError", (e) => {
  const last = Number(sessionStorage.getItem("marches:reloaded") || 0);
  if (Date.now() - last > 60_000) {
    sessionStorage.setItem("marches:reloaded", String(Date.now()));
    e.preventDefault();
    location.reload();
  }
});

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
