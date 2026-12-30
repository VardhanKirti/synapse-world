import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./world-polish.css";
import "./product.css";
import "./world-explorer.css";
import App from "./App.tsx";
import { goatCounterUrl, startVisitorCounting } from "./visitors.ts";

if (goatCounterUrl) startVisitorCounting(goatCounterUrl);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
