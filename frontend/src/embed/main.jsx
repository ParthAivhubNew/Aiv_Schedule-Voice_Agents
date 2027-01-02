import React from "react";
import ReactDOM from "react-dom/client";
import { Tooltips } from "../components/Tooltips";
import { TextCounters } from "../components/TextCounters";
import { DialogHost } from "../plugins/leadgen/Dialogs";
import "../app/global.css";
import { EmbedApp } from "./EmbedApp";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <EmbedApp />
    <DialogHost />
    <Tooltips />
    <TextCounters />
  </React.StrictMode>
);
