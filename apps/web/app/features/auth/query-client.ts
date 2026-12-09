import { ApiError, getGetMeQueryKey } from "@careeros/api-client";
import { MutationCache, type Query, QueryCache, QueryClient } from "@tanstack/react-query";

import { markSignInOutdated } from "./sign-in-outdated";

/** The API error code, or undefined when the request never got an answer (offline, CORS, ...). */
export function errorCode(error: unknown): string | undefined {
  return error instanceof ApiError ? error.code : undefined;
}

const [meUrl] = getGetMeQueryKey();

// Any 401 means the session ended: ask /me again so the sign-in guard sends the user to /sign-in.
// When /me itself answers 401, drop its old answer (a failed refetch keeps it), so no screen still
// thinks the user is signed in; asking /me again here would ask forever.
// A 403 acceptance_required (new terms) asks /me again too, so the sign-in guard shows the questions.
function onSessionEnded(error: unknown, query?: Query<unknown, unknown>) {
  if (errorCode(error) === "acceptance_required") {
    return void queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
  }
  if (errorCode(error) !== "unauthenticated") return;
  if (query?.queryKey[0] === meUrl) query.setState({ data: undefined, dataUpdatedAt: 0 });
  else void queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
}

// Shared cache for server data, also used by route loaders outside React.
export const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (error, query) => onSessionEnded(error, query) }),
  mutationCache: new MutationCache({
    onError: (error) => {
      // The fetcher already asked /me for a fresh cookie and tried once more.
      if (errorCode(error) === "csrf_failed") markSignInOutdated();
      onSessionEnded(error);
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // A 4xx answer will not change on a retry; only network and server errors are tried again.
      retry: (failures, error) =>
        failures < 3 && !(error instanceof ApiError && error.status < 500),
    },
  },
});
