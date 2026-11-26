import { createBrowserRouter, Navigate } from "react-router";
import { AppLayout } from "@/app/AppLayout";
import { ConsultaPage } from "@/pages/ConsultaPage";
import { LibraryPage } from "@/pages/LibraryPage";

export const router = createBrowserRouter([
  {
    path: "/",
    element: <AppLayout />,
    children: [
      {
        index: true,
        element: <LibraryPage />,
      },
      {
        path: "consulta",
        element: <ConsultaPage />,
      },
      {
        path: "*",
        element: <Navigate to="/" replace />,
      },
    ],
  },
]);
