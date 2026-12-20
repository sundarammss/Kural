import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import {
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import "./index.css";
import "./App.css";
import App from "./App";
const root = createRootRoute({ component: App });
const children = [
  "/",
  "/voice",
  "/inventory",
  "/sales",
  "/credit",
  "/employees",
  "/audit",
].map((path) => createRoute({ getParentRoute: () => root, path }));
const router = createRouter({ routeTree: root.addChildren(children) });
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
