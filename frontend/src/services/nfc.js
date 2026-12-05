/**
 * NFC API Server (Mock/Raspi) と通信するためのユーティリティ
 */

// ラズパイの中の NFC・読み上げサーバー（raspi/nfc/nfc_api_server.py）。
// 画面を開いている端末自身の localhost で、バックエンドの API（Vite の proxy 経由）とは別のもの
const NFC_SERVER_URL = 'http://localhost:8000';

/**
 * Raspberry Pi 側の OpenJTalk 読み上げが利用可能か確認する。
 * @returns {Promise<boolean>}
 */
export const isRaspiTtsAvailable = async () => {
    try {
        const response = await fetch(`${NFC_SERVER_URL}/health`);
        if (!response.ok) return false;

        const data = await response.json();
        return data.tts_available === true;
    } catch (error) {
        console.warn('Raspberry Pi TTS health check failed:', error);
        return false;
    }
};

/**
 * Raspberry Pi 側で OpenJTalk の読み上げを開始する。
 * @param {string} text
 * @returns {Promise<void>}
 */
export const speakOnRaspi = async (text) => {
    const response = await fetch(`${NFC_SERVER_URL}/speak`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text })
    });

    if (!response.ok) {
        throw new Error('Raspberry Pi TTS request failed');
    }
};

/**
 * NFCカードの読み取りを開始し、検出されたらコールバックを実行する
 * @param {Function} onSuccess - 成功時のコールバック (idm) => void
 * @param {Object} options - オプション { timeout: number }
 * @returns {Promise<void>}
 */
export const readNfcCard = async (onSuccess, options = {}) => {
    const timeout = options.timeout || 30;

    try {
        // 読み取り開始リクエスト
        const response = await fetch(`${NFC_SERVER_URL}/start-nfc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ timeout })
        });

        if (!response.ok) throw new Error('NFC読み取りの開始に失敗しました');

        // ポーリング開始
        await pollNfcStatus(onSuccess);

    } catch (error) {
        console.error('NFC読み取りエラー:', error);
        throw error;
    }
};

/**
 * NFC読み取り状態をポーリングする
 * @param {Function} onSuccess 
 * @returns {Promise<void>}
 */
const pollNfcStatus = (onSuccess) => {
    return new Promise((resolve, reject) => {
        const pollInterval = 500; // 0.5秒ごとに確認
        const maxRetries = 60; // 最大30秒 (0.5 * 60)
        let retries = 0;

        const checkStatus = async () => {
            try {
                const response = await fetch(`${NFC_SERVER_URL}/check-nfc`);
                if (!response.ok) {
                    console.warn("NFC status check failed, retrying...");
                } else {
                    const data = await response.json();

                    if (data.status === 'success' && data.idm) {
                        onSuccess(data.idm);
                        resolve();
                        return;
                    } else if (data.status === 'timeout') {
                        reject(new Error('NFC読み取りがタイムアウトしました'));
                        return;
                    }
                    // 'waiting' or 'idle' -> continue polling
                }

                retries++;
                if (retries >= maxRetries) {
                    reject(new Error('応答がありません（タイムアウト）'));
                    return;
                }

                setTimeout(checkStatus, pollInterval);

            } catch (error) {
                reject(error);
            }
        };

        setTimeout(checkStatus, pollInterval);
    });
};
