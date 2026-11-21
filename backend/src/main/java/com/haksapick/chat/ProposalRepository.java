package com.haksapick.chat;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ProposalRepository extends JpaRepository<PendingProposal, String> {}
