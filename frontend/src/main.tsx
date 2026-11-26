import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { ToastProvider } from "@/app/ToastContext";
import { WorkspaceProvider } from "@/app/WorkspaceContext";
import { router } from "@/app/router";
import "@/styles/tokens.css";
import "@/styles/global.css";
import "@/styles/markdown.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ToastProvider>
      <WorkspaceProvider>
        <RouterProvider router={router} />
      </WorkspaceProvider>
    </ToastProvider>
  </StrictMode>,
);
