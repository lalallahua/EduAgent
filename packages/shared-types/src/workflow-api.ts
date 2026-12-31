export async function requireOk(response: Response) {
  if (response.ok) return response;
  const body = await response.json();
  throw new Error(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body));
}

export async function readEvents(response: Response, receive: (name: string, data: unknown) => void) {
  await requireOk(response);
  if (!response.body) throw new Error("The server returned an empty event stream.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      buffer += value;
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const lines = block.split("\n");
        const name = lines.find((line) => line.startsWith("event: "))?.slice(7);
        const data = lines.filter((line) => line.startsWith("data: ")).map((line) => line.slice(6));
        if (name && data.length) receive(name, JSON.parse(data.join("\n")));
        boundary = buffer.indexOf("\n\n");
      }
    }
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
}
