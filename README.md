# Tool game offline

Tool cho game offline chơi một mình: cheat số, khoá máu, chỉnh tốc độ, sửa save và Việt hoá, chung một cửa sổ.

Chạy `VietHoaGame.exe` hoặc `run.bat` (cần Python 3.10 trở lên). Cửa sổ do Edge hoặc Chrome có sẵn trong máy vẽ, tự co theo màn hình.

## Cheat

Mở game, vào hẳn màn chơi, rồi chọn game trong mục **Đang chạy**. Game mua ở đâu cũng được. Tool còn tự liệt kê game của Steam, Epic, GOG; game khác thì bấm **Thêm thư mục game** (một game hoặc cả ổ chứa nhiều game).

1. Nhập số tiền đang hiện, bấm **Dò**.
2. Vào game tiêu bớt, nhập số mới. Lặp lại tới khi còn vài ô.
3. Đặt tên, bấm **Lưu**, rồi sửa, cộng thêm hoặc khoá. Nhớ mua thử một món cho chắc.

Game chỉ có thanh máu, không có số: chọn **Chỉ có thanh**, chụp lần đầu, rồi báo cho tool biết thanh vừa tăng hay vừa giảm.

Số đã lưu được nhớ theo từng game, lần sau mở lên tool tự tìm lại.

| Phím | Việc |
|---|---|
| Ctrl F1 tới F6 | Cộng thêm cho số thứ 1 tới 6 |
| Ctrl Shift F1 tới F6 | Khoá hoặc mở khoá số đó |
| Ctrl F9, F10, F11 | Chậm lại, nhanh lên, về bình thường |

### Chống số ảo

Game hay giữ nhiều bản của một con số, có bản chỉ để hiển thị, có bản bị dời chỗ mỗi lần đổi. Mỗi bước tool quét lại cả RAM, nối ô cũ với ô mới bằng các byte xung quanh và con trỏ trỏ tới nó, rồi sửa mọi bản cùng lúc. Trước khi ghi, tool kiểm tra chỗ đó còn đúng là con số cũ không. Xem `viethoa/cheat/find.py`.

### Các phần khác

- **Sửa save**: JSON, Lua, INI, XML, gzip, base64, RPG Maker MV/MZ, Unreal. Luôn sao lưu trước khi ghi. Save bị mã hoá thì không mở.
- **Tốc độ**: 0,5 tới 10 lần. Nạp `viethoa/native/tocdo*.dll` vào game, mã nguồn ở `native/tocdo.c`.
- **Tắt lệnh làm tụt số**: tìm đoạn code ghi vào một số rồi tắt nó, giống F6 của Cheat Engine.
- **UnityExplorer**: gắn, gỡ một nút cho game Unity.

Tool không mở game online và game có chống gian lận. Game có bảng xếp hạng thì đừng gửi điểm sau khi cheat. Cheat có thể làm mở thành tựu Steam.

## Việt hoá

Rút chữ từ game ra file để dịch, kiểm tra bản dịch, vá font thiếu dấu rồi cài vào game. Vào thẻ **Việt hoá**, bấm lần lượt:

1. **Quét**: nhận diện engine, ngôn ngữ có sẵn, font nào thiếu dấu.
2. **Xuất chữ**: tạo `projects/<game>/can_dich/phan_*.txt`.
3. Gửi các file đó kèm `HUONG_DAN.txt` cho Claude dịch, bỏ kết quả vào `da_dich`.
4. **Kiểm tra**: câu nào thiếu hoặc thừa mã sẽ ghi vào `loi.txt` và không được cài.
5. **Cài vào game**. Thoát game trước. Bản dịch ghi đè lên tiếng Anh, vào game là thấy.

Muốn bỏ thì bấm **Gỡ bản Việt hoá**.

Thư mục trong `projects` do tool tự tạo cho từng game mày chọn, không phải làm sẵn. Tool dùng chung cho mọi game cùng engine.

### Game Unity không sửa file được

Tool tự chuyển sang **dịch lúc game chạy** (hoặc tick ô đó để ép dùng):

1. Bấm **Xuất chữ** lần đầu: tool gắn BepInEx và XUnity.AutoTranslator vào game.
2. Mở game chơi, đi qua càng nhiều màn hình càng tốt. Chữ nào hiện ra thì được ghi lại, không gửi đi đâu.
3. Bấm **Xuất chữ** lần nữa để lấy file cần dịch, dịch xong bấm **Cài**. Game đang mở thì bấm Alt+R là thấy.
4. Chơi thêm gặp câu mới thì lặp lại bước 3, chỉ xuất những câu chưa dịch.

Không dùng cho game online hay game có chống gian lận.

Dòng lệnh:

    python -m viethoa steam
    python -m viethoa quet "D:\SteamLibrary\steamapps\common\Ten Game"
    python -m viethoa xuat|kiemtra|cai|go "..."

## Hỗ trợ

| Engine | Chữ | Vá font | Đã thử trên |
|---|---|---|---|
| Unity (Mono) | Unity Localization | TextMeshPro, TTF | Shogun Showdown |
| Unity | I2 Localization, TextAsset CSV/JSON | TextMeshPro, TTF | chưa thử game thật |
| Unity bị khoá file, IL2CPP | gom chữ trên màn hình | dùng font của game | Cat God Ranch |
| Unreal 4/5 | `.locres` trong `.pak` | `.ufont` | As We Descend |
| LÖVE | file Lua | TTF | Balatro |
| Godot 3 | `.translation` trong `.pck` | TTF | Luck be a Landlord |
| Godot 4 | `.translation` trong `.pck` | TTF | chưa thử game thật |
| RPG Maker MV/MZ | `data/*.json` | TTF | dữ liệu tự tạo |
| Ren'Py | `.rpy`, `.rpa` | không | dữ liệu tự tạo |
| Java, file rời | JSON, key=value | TTF | Slay the Spire (chỉ quét) |

Không hỗ trợ: game mã hoá hoặc khoá dữ liệu ngoài Unity (tool báo rồi dừng), game online, chữ nằm trong ảnh, Ren'Py chỉ có `.rpyc`, font OTF thiếu dấu, pak nén Oodle.

## Vá font

Tool không thay font. Nó lấy chữ gốc trong font của game rồi ghép thêm dấu, nên giữ đúng kiểu chữ, kể cả font pixel. Xem `viethoa/marks.py`.

## Phát triển

    pip install -r requirements.txt
    pip install ziglang
    python -m unittest discover tests

Thêm engine: tạo file trong `viethoa/engines/` có lớp kế thừa `Engine`, rồi thêm vào `find_engine`.

Chỉ dùng cho bản game mày sở hữu, chơi cá nhân. Đừng chia sẻ file game đã sửa.
