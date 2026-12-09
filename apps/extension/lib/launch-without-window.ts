/**
 * Test build only (`wxt build --mode e2e`): Playwright cannot drive Chrome's sign-in window, so
 * the end-to-end tests answer the authorize request themselves with the redirect address.
 */
export async function launchWithoutWindow({ url }: { url: string }): Promise<string> {
  const response = await fetch(url, { headers: { "X-CareerOS-Test-Build": "1" } });
  return response.text();
}
