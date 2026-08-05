// ============================================================
// Lorenzo Bot — أداة مستقلة: تنبيه المالك عند تغيّر الأدمن في أي جروب
// ============================================================
// الجزء ده مستخرج حرفيًا من main.go الأصلي بتاع البوت:
//
//	handleGroupPromote / handleGroupDemote / notifyOwnerAdminChange
//
// وبيشتغل كبرنامج منفصل تمامًا عن البوت الرئيسي، بنفس جلسة واتساب.
//
// ⚠️ تحذير تشغيل مهم:
// البرنامج ده بيستخدم نفس ملف جلسة واتساب (bot_session.db) بتاع البوت
// الرئيسي. متشغلوش في نفس الوقت اللي البوت الرئيسي شغال فيه — جلسة
// واتساب الواحدة (مفاتيح Signal session) مش مصممة إنها تتفتح من عمليتين
// (processes) منفصلتين في نفس اللحظة، وده ممكن يبوّظ الجلسة أو يسبب
// قطع اتصال غريب. شغّل واحد بس من الاتنين (إما البوت الرئيسي، أو الأداة
// دي) في المرة الواحدة.
//
// الوظيفة: يراقب حدث تغيير معلومات الجروب في كل الجروبات اللي البوت
// عضو فيها. لو حصلت ترقية/تنزيل أدمن، البوت مبيعلنش بأي حاجة في الجروب
// نفسه خالص. لو الجروب ده مفعّل فيه تنبيه خاص للمالك (admin_change_notify_owner
// جوه bot_data.json)، يبعت رسالة في الخاص لصاحب البوت بس (بالظبط زي ما
// البوت الأصلي بيعمل مع تنبيه المالك). لو مش مفعّل، مفيش أي تنبيه بيتبعت
// خالص — لا في الجروب ولا في الخاص.
//
// ملحوظة: تفعيل/إيقاف التنبيه لجروب معيّن (أوامر ..... و .ايقاف_.....
// في البوت الأصلي) مش متضمّن هنا — ده أمر مالك بس، متعمدين سبناه في
// البوت الرئيسي عشان منكررش منطق فحص هوية المالك (اللي فيه تعقيد بتاع
// LID) في نسختين. تقدر تفعّله يدويًا بالتعديل على bot_data.json مباشرة،
// أو نضيفه هنا لاحقًا لو محتاجه.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math/rand"
	"os"
	"sync"
	"time"

	_ "github.com/mattn/go-sqlite3"
	"go.mau.fi/whatsmeow"
	waProto "go.mau.fi/whatsmeow/binary/proto"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

// ============================================================
// إعدادات ثابتة — لازم تفضل نفس القيم اللي في البوت الأساسي main.go
// ============================================================
const botHeaderFixed = "🛡️ LORENZO BOT STORE\n📞 Owner: 01028779889\n" +
	"————————————————————\n\n"

func botHeader() string { return botHeaderFixed }

const OWNER_NUMBER = "201028779889"
const dataFile = "./data/bot_data.json"

// ============================================================
// هيكل بيانات البوت — نفس هيكل main.go الأصلي بالكامل (BotData)،
// نفس أسماء الحقول ونفس الأنواع حرفيًا. أغلب الحقول دي مش مستخدمة
// في الأداة دي، لكن لازم تفضل موجودة في الـ struct، عشان لو الملف ده
// شغال على نفس bot_data.json بتاع البوت الأصلي، عملية الحفظ (saveData)
// ميمسحش أي بيانات تانية (أكواد التفعيل، المستخدمين المعتمدين، الإيميلات
// المؤقتة، الاشتراكات...إلخ) لما يعيد كتابة الملف.
// ============================================================
type FakeMailAccount struct {
	Address string `json:"address"`
	Token   string `json:"token"`
}

type PendingSubscriber struct {
	Phone string
	Days  int
}

type ActivationCodeEntry struct {
	Phone     string `json:"phone"`
	Days      int    `json:"days"`
	CreatedAt int64  `json:"created_at"`
	ExpiresAt int64  `json:"expires_at"`
}

type SentMsgRecord struct {
	ID   types.MessageID
	Time int64
}

type KickedGroupInfo struct {
	SubscriberPhone string
	ExpMs           int64
	LastReminderAt  time.Time
}

type BotData struct {
	mu sync.RWMutex

	GroupAuthUsers         map[string]map[string]bool      `json:"group_auth_users"`
	HazarStatus            map[string]bool                 `json:"hazar_status"`
	MutedUsers             map[string]map[string]bool      `json:"muted_users"`
	GroupNames             map[string]string               `json:"group_names"`
	WhiteList              []string                        `json:"white_list"`
	Subscriptions          map[string]int64                `json:"subscriptions"`
	GlobalTrialStart       int64                           `json:"global_trial_start"`
	AutoKickStatus         map[string]bool                 `json:"auto_kick_status"`
	StoryDeleteEnabled     map[string]bool                 `json:"story_delete_enabled"`
	AdminChangeNotifyOwner map[string]bool                 `json:"admin_change_notify_owner"`
	StrikeKickEnabled      map[string]bool                 `json:"strike_kick_enabled"`
	UserStrikeCount        map[string]map[string]int       `json:"user_strike_count"`
	CodeBurned             bool                            `json:"code_burned"`
	SiteAdmins             map[string]bool                 `json:"site_admins"`
	ActivationCodes        map[string]*ActivationCodeEntry `json:"activation_codes"`
	UsedActivationCodes    map[string]int64                `json:"used_activation_codes"`

	FakeMailAccounts map[string][]FakeMailAccount `json:"fake_mail_accounts"`
	FakeMailSentIDs  map[string]bool              `json:"fake_mail_sent_ids"`

	AuthorizedUsers map[string]bool `json:"authorized_users"`

	PendingCode              string                        `json:"-"`
	ActiveCode               string                        `json:"-"`
	PendingInvite            string                        `json:"-"`
	PendingWhiteList         string                        `json:"-"`
	LastAuthList             []string                      `json:"-"`
	LastCommandTime          map[string]int64              `json:"-"`
	WarnedUsers              map[string]bool               `json:"-"`
	PendingJoins             map[string]map[string]int64   `json:"-"`
	PendingAddEmail          map[string]bool               `json:"-"`
	ImageFilterEnabled       map[string]bool               `json:"-"`
	PendingOCRRequests       map[string]bool               `json:"-"`
	PendingBroadcast         map[string]bool               `json:"-"`
	BroadcastAwaitingChoice  map[string]bool               `json:"-"`
	BroadcastMentionChoice   map[string]bool               `json:"-"`
	BroadcastInProgress      map[string]bool               `json:"-"`
	BroadcastCancelRequested map[string]bool               `json:"-"`
	PendingGroupSubscriber   map[string]*PendingSubscriber `json:"-"`
	KickedGroups             map[string]*KickedGroupInfo   `json:"-"`

	PendingHereBroadcast         map[string]bool   `json:"-"`
	HereBroadcastTarget          map[string]string `json:"-"`
	HereBroadcastAwaitingChoice  map[string]bool   `json:"-"`
	HereMentionChoice            map[string]bool   `json:"-"`
	PendingPrivateGroupBroadcast map[string]bool   `json:"-"`
	PrivateGroupBroadcastTarget  map[string]string `json:"-"`

	SentMessagesLog map[string][]SentMsgRecord `json:"-"`

	ChatBotState map[string]string

	RecentSentIDs map[string]int64 `json:"-"`
}

var bd = &BotData{}

func initBotData() {
	bd.GroupAuthUsers = make(map[string]map[string]bool)
	bd.HazarStatus = make(map[string]bool)
	bd.MutedUsers = make(map[string]map[string]bool)
	bd.GroupNames = make(map[string]string)
	bd.Subscriptions = make(map[string]int64)
	bd.AutoKickStatus = make(map[string]bool)
	bd.StoryDeleteEnabled = make(map[string]bool)
	bd.AdminChangeNotifyOwner = make(map[string]bool)
	bd.StrikeKickEnabled = make(map[string]bool)
	bd.UserStrikeCount = make(map[string]map[string]int)
	bd.FakeMailAccounts = make(map[string][]FakeMailAccount)
	bd.FakeMailSentIDs = make(map[string]bool)
	bd.AuthorizedUsers = make(map[string]bool)
	bd.LastCommandTime = make(map[string]int64)
	bd.WarnedUsers = make(map[string]bool)
	bd.PendingJoins = make(map[string]map[string]int64)
	bd.PendingAddEmail = make(map[string]bool)
	bd.ImageFilterEnabled = make(map[string]bool)
	bd.PendingOCRRequests = make(map[string]bool)
	bd.PendingBroadcast = make(map[string]bool)
	bd.BroadcastAwaitingChoice = make(map[string]bool)
	bd.BroadcastMentionChoice = make(map[string]bool)
	bd.BroadcastInProgress = make(map[string]bool)
	bd.BroadcastCancelRequested = make(map[string]bool)
	bd.SiteAdmins = make(map[string]bool)
	bd.ActivationCodes = make(map[string]*ActivationCodeEntry)
	bd.UsedActivationCodes = make(map[string]int64)
	bd.PendingGroupSubscriber = make(map[string]*PendingSubscriber)
	bd.KickedGroups = make(map[string]*KickedGroupInfo)
	bd.PendingHereBroadcast = make(map[string]bool)
	bd.HereBroadcastTarget = make(map[string]string)
	bd.HereBroadcastAwaitingChoice = make(map[string]bool)
	bd.HereMentionChoice = make(map[string]bool)
	bd.PendingPrivateGroupBroadcast = make(map[string]bool)
	bd.PrivateGroupBroadcastTarget = make(map[string]string)
	bd.SentMessagesLog = make(map[string][]SentMsgRecord)
	bd.ChatBotState = make(map[string]string)
	bd.RecentSentIDs = make(map[string]int64)
}

func saveData() {
	bd.mu.RLock()
	defer bd.mu.RUnlock()
	_ = os.MkdirAll("./data", 0755)
	b, _ := json.MarshalIndent(bd, "", "  ")
	_ = os.WriteFile(dataFile, b, 0644)
}

func loadData() {
	b, err := os.ReadFile(dataFile)
	if err != nil {
		return
	}
	_ = json.Unmarshal(b, bd)
	if bd.GroupAuthUsers == nil {
		bd.GroupAuthUsers = make(map[string]map[string]bool)
	}
	if bd.HazarStatus == nil {
		bd.HazarStatus = make(map[string]bool)
	}
	if bd.MutedUsers == nil {
		bd.MutedUsers = make(map[string]map[string]bool)
	}
	if bd.GroupNames == nil {
		bd.GroupNames = make(map[string]string)
	}
	if bd.Subscriptions == nil {
		bd.Subscriptions = make(map[string]int64)
	}
	if bd.AutoKickStatus == nil {
		bd.AutoKickStatus = make(map[string]bool)
	}
	if bd.StoryDeleteEnabled == nil {
		bd.StoryDeleteEnabled = make(map[string]bool)
	}
	if bd.AdminChangeNotifyOwner == nil {
		bd.AdminChangeNotifyOwner = make(map[string]bool)
	}
	if bd.StrikeKickEnabled == nil {
		bd.StrikeKickEnabled = make(map[string]bool)
	}
	if bd.UserStrikeCount == nil {
		bd.UserStrikeCount = make(map[string]map[string]int)
	}
	if bd.FakeMailAccounts == nil {
		bd.FakeMailAccounts = make(map[string][]FakeMailAccount)
	}
	if bd.FakeMailSentIDs == nil {
		bd.FakeMailSentIDs = make(map[string]bool)
	}
	if bd.AuthorizedUsers == nil {
		bd.AuthorizedUsers = make(map[string]bool)
	}
	if bd.SiteAdmins == nil {
		bd.SiteAdmins = make(map[string]bool)
	}
	if bd.ActivationCodes == nil {
		bd.ActivationCodes = make(map[string]*ActivationCodeEntry)
	}
	if bd.UsedActivationCodes == nil {
		bd.UsedActivationCodes = make(map[string]int64)
	}
	if bd.PendingAddEmail == nil {
		bd.PendingAddEmail = make(map[string]bool)
	}
	if bd.ImageFilterEnabled == nil {
		bd.ImageFilterEnabled = make(map[string]bool)
	}
	if bd.PendingOCRRequests == nil {
		bd.PendingOCRRequests = make(map[string]bool)
	}
	if bd.BroadcastAwaitingChoice == nil {
		bd.BroadcastAwaitingChoice = make(map[string]bool)
	}
	if bd.BroadcastMentionChoice == nil {
		bd.BroadcastMentionChoice = make(map[string]bool)
	}
	if bd.BroadcastInProgress == nil {
		bd.BroadcastInProgress = make(map[string]bool)
	}
	if bd.BroadcastCancelRequested == nil {
		bd.BroadcastCancelRequested = make(map[string]bool)
	}
	if bd.PendingHereBroadcast == nil {
		bd.PendingHereBroadcast = make(map[string]bool)
	}
	if bd.HereBroadcastTarget == nil {
		bd.HereBroadcastTarget = make(map[string]string)
	}
	if bd.HereBroadcastAwaitingChoice == nil {
		bd.HereBroadcastAwaitingChoice = make(map[string]bool)
	}
	if bd.HereMentionChoice == nil {
		bd.HereMentionChoice = make(map[string]bool)
	}
	if bd.PendingPrivateGroupBroadcast == nil {
		bd.PendingPrivateGroupBroadcast = make(map[string]bool)
	}
	if bd.PrivateGroupBroadcastTarget == nil {
		bd.PrivateGroupBroadcastTarget = make(map[string]string)
	}
	if bd.SentMessagesLog == nil {
		bd.SentMessagesLog = make(map[string][]SentMsgRecord)
	}
	if bd.ChatBotState == nil {
		bd.ChatBotState = make(map[string]string)
	}
}

// ============================================================
// أدوات الإرسال بتاعة واتساب (whatsmeow) — منسوخة من main.go
// ============================================================
var waCli *whatsmeow.Client

func simulateTyping(to types.JID) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = waCli.SendChatPresence(ctx, to, types.ChatPresenceComposing, types.ChatPresenceMediaText)
	time.Sleep(time.Duration(900+rand.Intn(1400)) * time.Millisecond)
	_ = waCli.SendChatPresence(ctx, to, types.ChatPresencePaused, types.ChatPresenceMediaText)
}

func logSendError(kind string, to types.JID, err error) {
	if err != nil {
		fmt.Printf("send %s to %s failed: %v\n", kind, to.String(), err)
	}
}

func sendMention(to types.JID, text string, mentioned []string) {
	simulateTyping(to)
	_, err := waCli.SendMessage(context.Background(), to, &waProto.Message{
		ExtendedTextMessage: &waProto.ExtendedTextMessage{
			Text: proto.String(text),
			ContextInfo: &waProto.ContextInfo{
				MentionedJID: mentioned,
			},
		},
	})
	logSendError("mention", to, err)
}

// ============================================================
// الجزء الأساسي: تنبيه المالك عند تغيّر الأدمن في أي جروب
// (منسوخ حرفيًا من main.go: handleGroupPromote / handleGroupDemote /
// notifyOwnerAdminChange)
// ============================================================

func handleGroupPromote(evt *events.GroupInfo) {
	var byUser string
	if evt.Sender != nil {
		byUser = evt.Sender.User
	}
	for _, jid := range evt.Promote {
		mentioned := []string{jid.String()}
		text := botHeader() + "👑 مبروك يا @" + jid.User + "!\nبقيت أدمن في الجروب ✅"
		if byUser != "" && byUser != jid.User {
			text += "\nبواسطة: @" + byUser
			mentioned = append(mentioned, evt.Sender.String())
		}
		notifyOwnerAdminChange(evt.JID, text, mentioned)
	}
}

func handleGroupDemote(evt *events.GroupInfo) {
	var byUser string
	if evt.Sender != nil {
		byUser = evt.Sender.User
	}
	for _, jid := range evt.Demote {
		mentioned := []string{jid.String()}
		text := botHeader() + "⬇️ تنبيه!\nتم سحب صلاحية الأدمن من @" + jid.User
		if byUser != "" && byUser != jid.User {
			text += "\nبواسطة: @" + byUser
			mentioned = append(mentioned, evt.Sender.String())
		}
		notifyOwnerAdminChange(evt.JID, text, mentioned)
	}
}

func notifyOwnerAdminChange(groupJID types.JID, groupText string, mentioned []string) {
	chatID := groupJID.String()
	bd.mu.RLock()
	enabled := bd.AdminChangeNotifyOwner[chatID]
	groupName := bd.GroupNames[chatID]
	bd.mu.RUnlock()
	if !enabled {
		return
	}
	if groupName == "" {
		groupName = chatID
	}
	ownerJID, err := types.ParseJID(OWNER_NUMBER + "@s.whatsapp.net")
	if err != nil {
		return
	}
	privateText := "📋 *(جروب: " + groupName + ")*\n\n" + groupText
	sendMention(ownerJID, privateText, mentioned)
}

// handleGroupAdminEvent: نسخة مختصرة من handleGroupUpdate الأصلية — بتتعامل
// بس مع تحديث اسم الجروب (عشان يظهر صح في تنبيه المالك) وترقية/تنزيل الأدمن.
// من غير باقي الأجزاء (ترحيب أعضاء جدد، دخول/خروج البوت من الجروب، إلخ)
// اللي مالهاش علاقة بتنبيهات الأدمن.
func handleGroupAdminEvent(evt *events.GroupInfo) {
	chatID := evt.JID.String()

	if evt.Name != nil {
		bd.mu.Lock()
		bd.GroupNames[chatID] = evt.Name.Name
		bd.mu.Unlock()
		saveData()
	}

	if len(evt.Promote) > 0 {
		handleGroupPromote(evt)
	}
	if len(evt.Demote) > 0 {
		handleGroupDemote(evt)
	}
}

// ============================================================
// الاتصال بواتساب — بيستخدم جلسة موجودة بالفعل بس (bot_session.db)،
// من غير أي عرض QR. لو مفيش جلسة، البرنامج بيوقف ويطلب تشغيل البوت
// الأساسي الأول لعمل الربط.
// ============================================================
func connectWithRetry() {
	delay := 5 * time.Second
	for attempt := 1; ; attempt++ {
		if waCli.IsConnected() {
			return
		}
		if err := waCli.Connect(); err == nil {
			return
		}
		fmt.Printf("WhatsApp connect failed (attempt %d): %v\n", attempt, err)
		fmt.Printf("Retrying in %s...\n", delay)
		time.Sleep(delay)
		if delay < time.Minute {
			delay *= 2
			if delay > time.Minute {
				delay = time.Minute
			}
		}
	}
}

func main() {
	rand.Seed(time.Now().UnixNano())
	_ = os.MkdirAll("./data", 0755)

	initBotData()
	loadData()

	dbLog := waLog.Stdout("DB", "WARN", true)
	container, err := sqlstore.New(context.Background(), "sqlite3", "file:./data/bot_session.db?_foreign_keys=on", dbLog)
	if err != nil {
		panic(fmt.Sprintf("DB error: %v", err))
	}

	deviceStore, err := container.GetFirstDevice(context.Background())
	if err != nil {
		panic(fmt.Sprintf("Device error: %v", err))
	}

	clientLog := waLog.Stdout("Client", "WARN", true)
	waCli = whatsmeow.NewClient(deviceStore, clientLog)

	if waCli.Store.ID == nil {
		fmt.Println("⚠️ مفيش جلسة واتساب مسجّلة في ./data/bot_session.db")
		fmt.Println("شغّل البوت الأساسي مرة واحدة الأول عشان يعمل ربط بالـ QR،")
		fmt.Println("وبعدين استخدم نفس ملف الجلسة هنا وشغّل الأداة دي.")
		os.Exit(1)
	}

	waCli.AddEventHandler(func(evt interface{}) {
		switch v := evt.(type) {
		case *events.GroupInfo:
			go handleGroupAdminEvent(v)
		case *events.Connected:
			fmt.Println("✅ أداة تنبيهات الأدمن شغالة")
		case *events.Disconnected:
			fmt.Println("انقطع الاتصال، بيحاول يرجع...")
			go connectWithRetry()
		case *events.LoggedOut:
			fmt.Println("⚠️ تم تسجيل الخروج من الجلسة. البرنامج هيوقف.")
			os.Exit(1)
		}
	})

	if err = waCli.Connect(); err != nil {
		panic(err)
	}

	select {}
}
