# 71社監視の外部起動

承認・反映後に日本時間固定のMac 1台、1ユーザーだけに登録する。
Python 3.9以上とGitHub CLIを使用。GitHub.comの既存認証とActionsの読取・起動権限が必要。
リポジトリ直下から操作する。probeで一覧の読取に失敗した場合は登録しない。

```sh
python3 maintenance/test_legacy71_wakeup.py
python3 maintenance/legacy71_wakeup.py --probe
mkdir -p "$HOME/Library/LaunchAgents"
target="$HOME/Library/LaunchAgents/local.pharma.legacy71.plist"
python3 maintenance/legacy71_wakeup.py --plist > "$target" &&
plutil -lint "$target" && launchctl bootstrap "gui/$(id -u)" "$target"
```

04:45 JSTのログイン中に起動。04:50以降は遅れても実行しない。
既存の実行中・直近20分のmain実行を優先。予約後のエラーやID不明でも同日再送しない。
~/Library/Logs/legacy71/ の wake.log と error.log および日付.lock を確認する。
当日の記録なしは未起動、FAILEDは要確認。IDがあっても保存・公開の成否はActionsで確認。
電源断・ログアウト時の起動は保証されない。照会後に別の定期起動が入る競合は
既存のworkflow concurrency取得後に最新mainの71社取得時刻を照合し、直近20分内の保存が揃えば収集を省略する。保存失敗は完了とは扱わない。
停止は launchctl bootout "gui/$(id -u)/local.pharma.legacy71" で行い、登録ファイルを退避する。
