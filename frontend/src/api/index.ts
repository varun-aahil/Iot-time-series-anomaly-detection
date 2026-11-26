import { http } from "./client";
import { mockApi } from "./mock";
import type {
  HistoryParams,
  HistoryResponse,
  MachineInfo,
  Me,
  ModelType,
  PredictRequest,
  PredictResponse,
  StreamSourceResponse,
  TokenResponse,
} from "./types";

export const USE_MOCK = import.meta.env["VITE_USE_MOCK"] === "true";

const realApi = {
  async login(username: string, password: string) {
    return (await http.post<TokenResponse>("/api/login", { username, password })).data;
  },
  async logout() {
    await http.post("/api/logout");
  },
  async me() {
    return (await http.get<Me>("/api/me")).data;
  },
  async machines(modelType: ModelType = "lstm_autoencoder") {
    return (await http.get<MachineInfo[]>("/api/machines", { params: { model_type: modelType } })).data;
  },
  async history(params: HistoryParams) {
    return (await http.get<HistoryResponse>("/api/history", { params })).data;
  },
  async streamSource(machineId: string, offset = 0, limit = 10) {
    return (
      await http.get<StreamSourceResponse>("/api/stream-source", {
        params: { machine_id: machineId, offset, limit },
      })
    ).data;
  },
  async predict(body: PredictRequest) {
    return (await http.post<PredictResponse>("/api/predict", body)).data;
  },
};

export const api: typeof realApi = USE_MOCK ? mockApi : realApi;
export * from "./types";
