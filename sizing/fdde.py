"""FDDE: tiến hóa vi phân có bộ điều khiển tham số theo phản hồi.

Cài đặt lại theo bài báo (truy cập mở, CC BY-NC-ND 4.0):
  T. Hoang, G. H. Duong, "Feedback-Driven Differential Evolution Model for Device Sizing Optimization
  in Analog Circuit Design", IEEE Access, vol. 14, pp. 47597-47613, 2026. DOI 10.1109/ACCESS.2026.3676156

Theo bài:
  - Đột biến DE/rand/1 (1), lai ghép nhị thức (2), chọn lọc tham lam (3).
  - Mỗi cá thể có F_i, CR_i riêng, khởi tạo ngẫu nhiên trong (0, 1).
  - Tại các thời điểm kiểm tra (t > θ):
      * F_rate, CR_rate (khởi tạo 0,5) học theo F*, CR* của cá thể tốt nhất, công thức (6)-(7), bước δ.
      * Cá thể đã thắng ít nhất một lần trong cửa sổ: F_i, CR_i nhân (1 ± φ), hướng chọn ngẫu nhiên
        với xác suất do F_rate, CR_rate quyết định, công thức (4)-(5).
      * Cá thể giậm chân (không thắng lần nào): phạt, đẩy F_i, CR_i về phía ngược lại với bước 2φ, (8)-(9).
      * Giá trị ra ngoài [0, 1] được đặt lại 0,5. Bộ đếm count_i về 0.
  - Lịch kiểm tra theo dãy Fibonacci, khoảng cách lớn nhất θmax.
  - Thông số trong bảng 5 của bài: φ = 0,09, δ = 0,1, θmax = 13.

Chỗ cài đặt phải tự chọn (bài không nói rõ, hoặc khác bài toán):
  - Bài tối đa hóa FoM và xử lý ràng buộc bằng điểm âm / điểm 0. Ở đây tối thiểu hóa công suất có ràng buộc,
    nên chọn lọc dùng luật khả thi (Deb): khả thi thắng không khả thi; hai thiết kế không khả thi thì so tổng
    vi phạm; hai thiết kế khả thi thì so công suất. DE đối chứng dùng đúng luật này để so công bằng.
  - Lịch kiểm tra: hiểu θmax là "chặn trên" như lời văn của bài: khi b ≥ θmax thì θ ← θ + θmax,
    không cộng thêm bước Fibonacci nữa.
  - Biến được chuẩn hóa về [0, 1] (thang log), vượt biên thì kẹp lại (bài: "simple bound-handling").
"""
from __future__ import annotations

import numpy as np


def vi_pham(g: np.ndarray) -> np.ndarray:
    return np.sum(np.maximum(g, 0.0), axis=1)


def tot_hon(f1, cv1, f2, cv2) -> np.ndarray:
    """Luật Deb: phần tử 1 tốt hơn phần tử 2 (so từng cặp, mảng)."""
    return np.where((cv1 <= 0) & (cv2 <= 0), f1 < f2, np.where((cv1 <= 0) | (cv2 <= 0), cv1 <= 0, cv1 < cv2))


def toi_uu(danh_gia, D: int, pop: int = 20, gen: int = 100, seed: int = 1, che_do: str = "fdde",
           F: float = 0.5, CR: float = 0.5, phi: float = 0.09, delta: float = 0.1, theta_max: int = 13,
           ghi_tham_so=None, X0=None):
    """danh_gia(U) -> (f, g): f mảng (n,), g mảng (n, m), g <= 0 là đạt.
    che_do = "fdde" (bộ điều khiển phản hồi) hoặc "de" (F, CR cố định).
    X0: các thiết kế khởi đầu có sẵn (đã chuẩn hóa về [0, 1]); phần còn lại của quần thể lấy ngẫu nhiên."""
    rng = np.random.default_rng(seed)
    X = rng.random((pop, D))
    if X0 is not None:
        X0 = np.clip(np.asarray(X0, float)[-pop:], 0.0, 1.0)
        X[:len(X0)] = X0
    f, g = danh_gia(X)
    cv = vi_pham(g)
    if che_do == "fdde":
        Fi, CRi = rng.random(pop), rng.random(pop)
    else:
        Fi, CRi = np.full(pop, F), np.full(pop, CR)
    count = np.zeros(pop, int)
    F_rate = CR_rate = 0.5
    a, b, theta = 0, 1, 0
    for t in range(gen):
        # ---- đột biến (1) và lai ghép (2) ----
        U = np.empty_like(X)
        for i in range(pop):
            p, q, r = rng.choice([k for k in range(pop) if k != i], 3, replace=False)
            V = X[p] + Fi[i] * (X[q] - X[r])
            mask = rng.random(D) <= CRi[i]
            mask[rng.integers(D)] = True
            U[i] = np.clip(np.where(mask, V, X[i]), 0.0, 1.0)
        fu, gu = danh_gia(U)
        cvu = vi_pham(gu)
        # ---- chọn lọc (3) ----
        thang = tot_hon(fu, cvu, f, cv)
        X[thang], f[thang], g[thang], cv[thang] = U[thang], fu[thang], gu[thang], cvu[thang]
        count += thang
        if ghi_tham_so is not None:
            ghi_tham_so(t, Fi.copy(), CRi.copy(), F_rate, CR_rate)
        if che_do != "fdde" or not t > theta:
            continue
        # ---- bộ điều khiển phản hồi, tại thời điểm kiểm tra ----
        best = 0
        for k in range(1, pop):
            if tot_hon(f[k:k + 1], cv[k:k + 1], f[best:best + 1], cv[best:best + 1])[0]:
                best = k
        F_rate *= (1 - delta) if Fi[best] <= 0.5 else (1 + delta)        # (6)
        CR_rate *= (1 - delta) if CRi[best] <= 0.5 else (1 + delta)      # (7)
        F_rate = F_rate if 0 <= F_rate <= 1 else 0.5
        CR_rate = CR_rate if 0 <= CR_rate <= 1 else 0.5
        # lịch Fibonacci, chặn trên θmax (bản đầu cộng cả bước Fibonacci lẫn θmax ở lần b chạm θmax,
        # tạo một khoảng trống 26 thế hệ; đã sửa thành một trong hai)
        if b >= theta_max:
            theta += theta_max
        elif count.max() > 0:
            a, b = b, a + b
            theta += min(b, theta_max)
        else:
            theta += a
        for i in range(pop):
            if count[i] > 0:   # (4)-(5)
                Fi[i] *= (1 - phi) if F_rate <= rng.random() else (1 + phi)
                CRi[i] *= (1 - phi) if CR_rate <= rng.random() else (1 + phi)
            else:              # phạt giậm chân (8)-(9)
                Fi[i] *= (1 + 2 * phi) if Fi[i] <= 0.5 else (1 - 2 * phi)
                CRi[i] *= (1 + 2 * phi) if CRi[i] <= 0.5 else (1 - 2 * phi)
            Fi[i] = Fi[i] if 0 <= Fi[i] <= 1 else 0.5
            CRi[i] = CRi[i] if 0 <= CRi[i] <= 1 else 0.5
        count[:] = 0
    return X, f, g
