package com.haksapick.chat;

import org.springframework.data.jpa.repository.JpaRepository;

interface RecommendationRepository extends JpaRepository<RecommendationRecord, String> {}
