import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App.jsx";
import "./index.scss";

const root = ReactDOM.createRoot(document.getElementById("react-root"));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
