package ai.varuna.boatlink;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtSession;

/**
 * The plastic detector ON THE PHONE: assets/floating.onnx (YOLO11n, the same model the app
 * runs: classes "plastic bottle", "floating plastic", 640 x 640, output [1, 6, 8400] =
 * cx, cy, w, h, one score per class, no NMS inside) on the camera's JPEG frames.
 *
 * A box comes back as {off, bottom, score}: off = the box centre, -1 left edge .. 1 right edge;
 * bottom = the box's lower edge, 0 top .. 1 bottom of the picture (what rl_captain._place reads).
 */
final class Detector {
    static final int SIZE = 640;
    static final float CONF = 0.361f, IOU = 0.5f;

    private final OrtEnvironment env;
    private final OrtSession session;
    private final String inputName;
    private final float[] input = new float[3 * SIZE * SIZE];
    private final int[] px = new int[SIZE * SIZE];
    private final Bitmap canvasBmp = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888);
    private final Canvas canvas = new Canvas(canvasBmp);
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    volatile long lastMs;
    volatile int lastCount;
    volatile float lastBest;

    Detector(Context ctx) throws Exception {
        env = OrtEnvironment.getEnvironment();
        byte[] model;
        try (InputStream in = ctx.getAssets().open("floating.onnx")) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] b = new byte[1 << 16];
            int n;
            while ((n = in.read(b)) > 0) bo.write(b, 0, n);
            model = bo.toByteArray();
        }
        OrtSession.SessionOptions o = new OrtSession.SessionOptions();
        o.setIntraOpNumThreads(4);
        o.setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT);
        try {
            o.addXnnpack(Collections.singletonMap("intra_op_num_threads", "4"));
        } catch (Exception ignored) {
            // plain CPU then
        }
        session = env.createSession(model, o);
        inputName = session.getInputNames().iterator().next();
    }

    /** One JPEG frame -> the plastic in it ({off, bottom, score}), best first. */
    synchronized List<float[]> detect(byte[] jpeg) throws Exception {
        long t0 = android.os.SystemClock.elapsedRealtime();
        Bitmap src = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.length);
        if (src == null) return Collections.emptyList();
        int w = src.getWidth(), h = src.getHeight();
        float scale = Math.min(SIZE / (float) w, SIZE / (float) h);
        int nw = Math.round(w * scale), nh = Math.round(h * scale);
        int padX = (SIZE - nw) / 2, padY = (SIZE - nh) / 2;
        canvas.drawColor(Color.rgb(114, 114, 114));                 // YOLO's letterbox grey
        canvas.drawBitmap(src, null, new Rect(padX, padY, padX + nw, padY + nh), paint);
        src.recycle();
        canvasBmp.getPixels(px, 0, SIZE, 0, 0, SIZE, SIZE);
        int plane = SIZE * SIZE;
        for (int i = 0; i < plane; i++) {
            int c = px[i];
            input[i] = ((c >> 16) & 0xff) / 255f;
            input[plane + i] = ((c >> 8) & 0xff) / 255f;
            input[2 * plane + i] = (c & 0xff) / 255f;
        }
        List<float[]> boxes = new ArrayList<>();                    // x1, y1, x2, y2, score (picture pixels)
        try (OnnxTensor t = OnnxTensor.createTensor(env, FloatBuffer.wrap(input), new long[]{1, 3, SIZE, SIZE});
             OrtSession.Result r = session.run(Collections.singletonMap(inputName, t))) {
            float[][][] out = (float[][][]) r.get(0).getValue();
            float[][] o = out[0];
            int rows = o.length, n = o[0].length;
            for (int i = 0; i < n; i++) {
                float best = 0;
                for (int k = 4; k < rows; k++) best = Math.max(best, o[k][i]);
                if (best < CONF) continue;
                float cx = (o[0][i] - padX) / scale, cy = (o[1][i] - padY) / scale;
                float bw = o[2][i] / scale, bh = o[3][i] / scale;
                boxes.add(new float[]{cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2, best});
            }
        }
        boxes.sort((a, b) -> Float.compare(b[4], a[4]));
        List<float[]> keep = new ArrayList<>();
        for (float[] b : boxes) {
            boolean dup = false;
            for (float[] k : keep) if (iou(b, k) > IOU) {
                dup = true;
                break;
            }
            if (!dup) keep.add(b);
            if (keep.size() >= 20) break;
        }
        List<float[]> res = new ArrayList<>();
        for (float[] b : keep) {
            float off = ((b[0] + b[2]) / 2 / w) * 2 - 1;
            float bottom = Math.min(1f, b[3] / h);
            res.add(new float[]{Math.max(-1f, Math.min(1f, off)), bottom, b[4]});
        }
        lastMs = android.os.SystemClock.elapsedRealtime() - t0;
        lastCount = res.size();
        lastBest = res.isEmpty() ? 0 : res.get(0)[2];
        return res;
    }

    private static float iou(float[] a, float[] b) {
        float ix = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]));
        float iy = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
        float in = ix * iy;
        float u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - in;
        return u <= 0 ? 0 : in / u;
    }
}
