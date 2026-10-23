import axios, { AxiosError } from "axios";
import { ApiError } from "./types";

export const TOKEN_KEY = "iot-monitor-token";

export const getToken = () =>
  typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string) => window.localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => window.localStorage.removeItem(TOKEN_KEY);

type ConnListener = (ok: boolean) => void;
const connListeners = new Set<ConnListener>();
export const onConnectionChange = (fn: ConnListener) => {
  connListeners.add(fn);
  return () => {
    connListeners.delete(fn);
  };
};
export const reportConnection = (ok: boolean) => connListeners.forEach((fn) => fn(ok));

export const http = axios.create({
  baseURL: import.meta.env["VITE_API_BASE_URL"] || "http://localhost:8000",
  timeout: 15000,
});

http.interceptors.request.use((config) => {
  const token = getToken();
  if (token) config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

http.interceptors.response.use(
  (res) => {
    reportConnection(true);
    return res;
  },
  (err: AxiosError<{ detail?: string }>) => {
    if (!err.response) {
      reportConnection(false);
      return Promise.reject(new ApiError("Can't reach the server", null));
    }
    reportConnection(true);
    const status = err.response.status;
    const isLogin = err.config?.url?.includes("/api/login");
    if (status === 401 && !isLogin) {
      clearToken();
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.assign("/login");
      }
    }
    const detail = err.response.data?.detail;
    return Promise.reject(
      new ApiError(typeof detail === "string" ? detail : `Request failed (${status})`, status),
    );
  },
);
