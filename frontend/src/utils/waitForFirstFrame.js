export function waitForFirstFrame(video, timeoutMs = 500) {
  return new Promise((resolve) => {
    let frameId;
    const finish = () => {
      clearTimeout(timer);
      if (frameId !== undefined && video.cancelVideoFrameCallback) {
        video.cancelVideoFrameCallback(frameId);
      }
      if (!video.requestVideoFrameCallback) {
        video.removeEventListener('playing', finish);
      }
      resolve();
    };
    const timer = setTimeout(finish, timeoutMs);

    if (video.requestVideoFrameCallback) {
      frameId = video.requestVideoFrameCallback(finish);
    } else {
      video.addEventListener('playing', finish, { once: true });
    }
  });
}
