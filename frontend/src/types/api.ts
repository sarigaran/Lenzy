export type PageMeta = {
  page: number;
  page_size: number;
  total: number;
  distribution?: Record<string, number>;
};

export type ApiEnvelope<T> = {
  data: T;
  meta?: PageMeta;
};

export type ApiErrorBody = {
  error: {
    code: string;
    message: string;
    status: number;
  };
};
