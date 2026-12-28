import React from "react";
import ReactDOM from "react-dom/client";
import { AdminApp } from "./AdminApp";
import { Tooltips } from "../components/Tooltips";
import { DialogHost } from "../plugins/leadgen/Dialogs";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <AdminApp />
    <DialogHost />
    <Tooltips />
  </React.StrictMode>,
);
