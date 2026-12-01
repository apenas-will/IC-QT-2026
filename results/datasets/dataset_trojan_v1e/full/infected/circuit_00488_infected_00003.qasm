OPENQASM 2.0;
include "qelib1.inc";
gate mcx q0,q1,q2,q3,q4 { h q4; cp(pi/2) q3,q4; h q4; h q3; t q3; cx q2,q3; tdg q3; h q3; cx q0,q3; t q3; cx q1,q3; tdg q3; cx q0,q3; t q3; cx q1,q3; tdg q3; h q3; t q3; cx q2,q3; tdg q3; h q3; h q4; cp(-pi/2) q3,q4; h q4; h q3; t q3; cx q2,q3; tdg q3; h q3; t q3; cx q1,q3; tdg q3; cx q0,q3; t q3; cx q1,q3; tdg q3; cx q0,q3; h q3; t q3; cx q2,q3; tdg q3; h q3; h q4; cp(pi/8) q0,q4; h q4; cx q0,q1; h q4; cp(-pi/8) q1,q4; h q4; cx q0,q1; h q4; cp(pi/8) q1,q4; h q4; cx q1,q2; h q4; cp(-pi/8) q2,q4; h q4; cx q0,q2; h q4; cp(pi/8) q2,q4; h q4; cx q1,q2; h q4; cp(-pi/8) q2,q4; h q4; cx q0,q2; h q4; cp(pi/8) q2,q4; h q4; }
qreg q[7];
mcx q[0],q[1],q[2],q[3],q[6];
mcx q[0],q[1],q[2],q[4],q[6];
mcx q[1],q[2],q[3],q[4],q[6];
ccx q[2],q[1],q[5];
cx q[2],q[1];
u(pi,pi/2,pi/2) q[2];
mcx q[0],q[1],q[3],q[4],q[6];
ccx q[1],q[0],q[5];
cx q[1],q[0];
ccx q[0],q[3],q[5];
cx q[0],q[3];
ccx q[3],q[4],q[5];
cx q[3],q[4];
