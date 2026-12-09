import { ApiError, getGetMeQueryKey } from "@careeros/api-client";
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

/** The API error code, or undefined when the request never got an answer (offline, CORS, ...). */
export function errorCode(error: unknown): string | undefined {
  return error instanceof ApiError ? error.code : undefined;
}

const [meUrl] = getGetMeQueryKey();

// Any 401 means the session ended: ask /me again so the sign-in guard sends the user to /sign-in.
// The /me query itself is left out, or its own 401 would ask again forever.
function onSessionEnded(error: unknown, queryKey?: readonly unknown[]) {
  if (errorCode(error) === "unauthenticated" && queryKey?.[0] !== meUrl) {
    void queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
  }
}

// Shared cache for server data, also used by route loaders outside React.
export const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (error, query) => onSessionEnded(error, query.queryKey) }),
  mutationCache: new MutationCache({ onError: (error) => onSessionEnded(error) }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // A 4xx answer will not change on a retry; only network and server errors are tried again.
      retry: (failures, error) =>
        failures < 3 && !(error instanceof ApiError && error.status < 500),
    },
  },
});
