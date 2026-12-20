import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // En desarrollo, Vite reenvía /v1/... a tu API (igual que hará nginx en Docker)
    proxy: { "/v1": "http://localhost:5000" },
  },
});