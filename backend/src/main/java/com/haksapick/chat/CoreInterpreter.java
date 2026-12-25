package com.haksapick.chat;

import com.haksapick.chat.ChatContract.CoreReply;
import com.haksapick.chat.ChatContract.CoreRequest;

public interface CoreInterpreter {
    CoreReply interpret(CoreRequest request);
    default CoreReply interpret(CoreRequest request, String owner) { return interpret(request); }
}
