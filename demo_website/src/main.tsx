import React, { Suspense } from "react"
import ReactDOM from "react-dom/client"
import { NextUIProvider } from "@nextui-org/react"
import App from "./App"
import "./index.css"

function Root() {
  return (
    <NextUIProvider>
      <Suspense fallback={<div className="p-6 text-white">加载中...</div>}>
        <App />
      </Suspense>
    </NextUIProvider>
  )
}

const root = document.getElementById("root")
if (root) {
  ReactDOM.createRoot(root).render(<Root />)
}
