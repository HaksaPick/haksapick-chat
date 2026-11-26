package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.util.List;

/** Internal read-only search boundary; owner is established by authenticated common Backend. */
interface ChatNoticeSearch {
    SearchResult search(String owner,SearchPlan plan,List<String> recentIds);
}
